# --- provision: espera a que cloud-init termine, apagado y reinicio en frío -----------
#
# Una espera de duración fija no sirve: las medidas en los tres servidores
# mostraron que cloud-init tarda entre 60 y 140 segundos según lo que instale y
# la carga del servidor. En su lugar se consulta al guest agent:
#
#   1. Que el agente responda con la IP de la máquina ya dice que ha arrancado
#      y, en una máquina recién creada, que apt ha terminado (el agente se
#      instala con cloud-init).
#   2. Además, a través del propio agente se ejecuta 'cloud-init status' dentro
#      de la máquina, que dice exactamente si ha terminado. Esto es
#      imprescindible en los nodos del clúster, donde el agente ya está
#      instalado de antes y responde mucho antes de que cloud-init acabe.
#
# Si el agente no permite ejecutar órdenes, se recurre solo al punto 1 con un
# pequeño margen, y se avisa.

ORDEN_CLOUDINIT_STATUS = ('{"execute":"guest-exec","arguments":{"path":"/usr/bin/cloud-init",'
                          '"arg":["status"],"capture-output":true}}')


def ahora():
    """Segundos enteros, como $SECONDS en bash."""
    return int(time.monotonic())


def limpiar_linea():
    if sys.stdout.isatty():
        sys.stdout.write("\r\033[K")
        sys.stdout.flush()


def json_o_nada(texto):
    try:
        return json.loads(texto)
    except ValueError:
        return None


def campo_return(datos, campo):
    """jq -r '.return.CAMPO // empty'."""
    if isinstance(datos, dict) and isinstance(datos.get("return"), dict):
        valor = datos["return"].get(campo)
        if valor is not None and valor is not False:
            return valor
    return None


def cloudinit_status(vm):
    """Ejecuta 'cloud-init status' dentro de la máquina a través del guest agent
    y devuelve su estado (done, running, error...), o None si no se ha podido
    consultar. Desde cloud-init 23.4 (Ubuntu 24.04), 'cloud-init status' escribe
    "done" aunque haya terminado con avisos; lo que lo distingue es el código de
    salida: 0 bien, 1 error, 2 terminado con avisos ("degraded")."""
    _, r, _ = virsh("qemu-agent-command", vm, "--timeout", "5", ORDEN_CLOUDINIT_STATUS)
    pid = campo_return(json_o_nada(r), "pid")
    if pid is None:
        return None
    pid = pid if isinstance(pid, str) else json.dumps(pid)
    for _ in range(10):
        time.sleep(1)
        _, s, _ = virsh("qemu-agent-command", vm, "--timeout", "5",
                        '{"execute":"guest-exec-status","arguments":{"pid":%s}}' % pid)
        datos = json_o_nada(s)
        if campo_return(datos, "exited") is not True:
            continue
        try:
            salida = base64.b64decode(campo_return(datos, "out-data") or "").decode("utf-8", "replace")
        except (ValueError, TypeError):
            salida = ""
        codigo = campo_return(datos, "exitcode")
        estado = ""
        for linea in salida.split("\n"):
            if linea.startswith("status:"):
                estado = linea[len("status:"):].lstrip(" ")
                break
        if estado == "done" and codigo in (2, "2"):
            estado = "degraded done"
        return estado
    return None


# Si la máquina llega a uno de estos estados durante la espera, ya no va a
# terminar: provision no la apaga hasta después. Lo más probable es que se haya
# reiniciado por dentro (su primer reinicio la apaga, ver «Reinicio en frío»), que
# la haya apagado el alumno o que haya fallado. Los demás estados («in shutdown»,
# «paused»...) no cuentan.
ESTADOS_PARADA = ("shut off", "crashed")


def se_ha_parado(o, vm):
    """¿Está apagada o ya no existe? Si es así, lo apunta en o.paradas. Que virsh
    falle no basta para darla por eliminada: libvirt tiene que contestar con la
    lista de máquinas, y ella no estar."""
    codigo, estado, _ = virsh("domstate", vm)
    if codigo == 0:
        if estado.strip() in ESTADOS_PARADA:
            o.paradas[vm] = "apagada"
    else:
        codigo, lista, _ = virsh("list", "--all", "--name")
        if codigo == 0 and vm not in lineas_no_vacias(lista):
            o.paradas[vm] = "eliminada"
    return vm in o.paradas


def sustituida(o, vm):
    """¿La máquina que se llama vm es ya otra? Pasa si, con la creación completa
    (el bloqueo del silo ya suelto), otra orden la elimina y la vuelve a crear
    con el mismo nombre: el alumno relanza la orden con --limpiar creyendo que
    se ha colgado. Entonces cuenta como eliminada y esta ejecución no la toca
    más (ni esperarla, ni quitarle el medio, ni reiniciarla). Si libvirt no da
    el UUID, o la máquina no existe, no se decide aquí."""
    if vm in o.sustituidas:
        return True
    creada = o.uuids.get(vm)
    if not creada:
        return False
    codigo, uuid, _ = virsh("domuuid", vm)
    if codigo != 0 or uuid.strip() in ("", creada):
        return False
    o.sustituidas.add(vm)
    o.paradas[vm] = "eliminada"
    limpiar_linea()
    print("AVISO: %s ya no es la máquina que ha creado esta orden: otra la ha eliminado y\n"
          "       vuelto a crear con el mismo nombre (¿ha lanzado la orden otra vez?).\n"
          "       Esta deja de ocuparse de ella; de la nueva se encarga la otra orden." % vm,
          file=sys.stderr)
    return True


def maquina_lista(o, vm):
    """¿Está la máquina lista? Deja la IP en o.ips_detectadas y el estado en
    o.estado_ci. Si se ha parado, queda en o.paradas."""
    if sustituida(o, vm):
        return False
    ip = obtener_ip_agente(vm)
    if not ip:
        # O todavía arranca o ya no está en marcha: solo entonces se pregunta
        se_ha_parado(o, vm)
        return False
    o.ip_vista[vm] = ip
    # Si se pidió IP fija, se exige esa IP concreta
    if o.ip_esperada.get(vm) and ip != o.ip_esperada[vm]:
        return False

    estado = cloudinit_status(vm)
    # La consulta tarda: si mientras tanto otra orden la ha sustituido, lo que
    # se ha leído es de la nueva
    if sustituida(o, vm):
        return False
    if estado is not None:
        o.fallos_consulta[vm] = 0
        o.asumido_desde.pop(vm, None)
        if estado == "done":
            o.ips_detectadas[vm], o.estado_ci[vm] = ip, "done"
            return True
        if estado in ("error", "degraded done"):
            o.ips_detectadas[vm], o.estado_ci[vm] = ip, "error"
            return True
        return False   # running, not run, disabled...

    # No se ha podido consultar cloud-init. Si pasa varias veces seguidas, se da
    # la máquina por lista en cuanto lleve GRACE_SECS respondiendo.
    o.fallos_consulta[vm] = o.fallos_consulta.get(vm, 0) + 1
    if o.fallos_consulta[vm] >= 3 and not (o.exigir_estado_ci or vm in o.exigir_estado_ci_de):
        if vm not in o.asumido_desde:
            o.asumido_desde[vm] = ahora()
        elif ahora() - o.asumido_desde[vm] >= o.esperas["GRACE_SECS"]:
            o.ips_detectadas[vm], o.estado_ci[vm] = ip, "asumido"
            return True
    return False


# --- Carga del servidor --------------------------------------------------------
#
# Con el disco del servidor saturado, cloud-init no termina a tiempo y repetir
# la orden falla igual. Solo se avisa: nunca impide seguir. Los umbrales están
# sin calibrar con datos de los servidores.

RUTA_LOADAVG = "/proc/loadavg"
RUTA_PRESION_IO = "/proc/pressure/io"
CARGA_ALTA_POR_NUCLEO = 1.0     # carga media de 5 minutos entre los núcleos
PRESION_IO_ALTA = 30.0          # % del último minuto con alguna tarea esperando al disco


def presion_io():
    """El avg60 de la línea «some» de /proc/pressure/io, o None si el núcleo no
    la da o no se puede leer."""
    try:
        with open(RUTA_PRESION_IO, encoding="ascii", errors="replace") as f:
            for linea in f:
                if linea.startswith("some "):
                    return float(dict(c.split("=", 1) for c in linea.split()[1:])["avg60"])
    except (OSError, ValueError, KeyError):
        pass
    return None


def carga_alta():
    """Si el servidor está muy cargado, cómo («carga media de 74 con 40
    núcleos; las tareas esperan al disco el 45 % del tiempo»); si no, o si
    no se puede medir, ""."""
    try:
        with open(RUTA_LOADAVG, encoding="ascii", errors="replace") as f:
            carga = float(f.read().split()[1])
    except (OSError, ValueError, IndexError):
        return ""
    nucleos = os.cpu_count()
    if not nucleos:
        return ""
    presion = presion_io()
    disco = presion is not None and presion > PRESION_IO_ALTA
    if not disco and carga / nucleos <= CARGA_ALTA_POR_NUCLEO:
        return ""
    texto = "carga media de %d con %d núcleos" % (round(carga), nucleos)
    if disco:
        texto += "; las tareas esperan al disco el %d %% del tiempo" % round(presion)
    return texto


def avisar_carga():
    """AVISO, antes de construir GlusterFS, si el servidor está muy cargado."""
    texto = carga_alta()
    if texto:
        avisar("AVISO: el servidor está muy cargado (%s)." % texto)
        avisar("       Es probable que la construcción tarde mucho o no termine a tiempo: si "
               "puede,")
        avisar("       hágala en otro momento.")


def consejo_carga():
    """El final del error 70: con el servidor muy cargado, sus cifras."""
    texto = carga_alta()
    if texto:
        return "El servidor está muy cargado (%s):\nrepita la orden más tarde." % texto
    return "Compruebe la carga del servidor (uptime) y vuelva a intentarlo."


def nota_carga():
    """Para cuando se agota una espera: "" si el servidor no está muy cargado."""
    texto = carga_alta()
    return "El servidor está muy cargado (%s)" % texto if texto else ""


def esperar_maquinas(o, vms, limite=None):
    """Espera hasta que todas las máquinas estén operativas o se agote el
    límite (WAIT_TIMEOUT si no se da). True si todas terminaron. A las que se
    apagan o se eliminan (quedan en o.paradas) no se las espera más."""
    if limite is None:
        limite = o.esperas["WAIT_TIMEOUT"]
    pendientes = list(vms)
    inicio = ahora()
    print("Esperando a que cloud-init termine de configurar %d máquina(s)." % len(pendientes))
    print("Puede tardar entre uno y tres minutos, según lo que haya que instalar.")
    while True:
        restantes = []
        for vm in pendientes:
            if maquina_lista(o, vm):
                transcurrido = ahora() - inicio
                limpiar_linea()
                estado, ip = o.estado_ci[vm], o.ips_detectadas[vm]
                if estado == "done":
                    print("✔ %s operativa tras %ds. IP: %s" % (vm, transcurrido, ip))
                elif estado == "error":
                    print("⚠ %s ha arrancado (IP %s), pero cloud-init informa de errores tras %ds."
                          % (vm, ip, transcurrido))
                    print("  Entre en la máquina y revise: sudo cloud-init status --long")
                else:
                    print("✔ %s responde tras %ds. IP: %s" % (vm, transcurrido, ip))
                    print("  (no se ha podido consultar el estado de cloud-init; se da por "
                          "terminado)")
            elif vm in o.sustituidas:
                pass        # ya lo ha dicho sustituida()
            elif vm in o.paradas:
                limpiar_linea()
                print(("AVISO: %s se ha apagado tras %ds, antes de que constara que había "
                       "terminado de configurarse." if o.paradas[vm] == "apagada" else
                       "AVISO: %s ya no existe: se ha eliminado durante la espera (tras %ds).")
                      % (vm, ahora() - inicio), file=sys.stderr)
            else:
                restantes.append(vm)
        pendientes = restantes
        if not pendientes:
            return not any(vm in o.paradas for vm in vms)

        transcurrido = ahora() - inicio
        if transcurrido >= limite:
            limpiar_linea()
            err = sys.stderr
            print("AVISO: no ha(n) terminado en %ds: %s" % (limite, " ".join(pendientes)),
                  file=err)
            carga = nota_carga()
            if carga:
                print("       %s:\n       por eso tarda más de lo normal." % carga, file=err)
            print("       Puede que siga(n) instalando paquetes. Compruebe su estado con:", file=err)
            for vm in pendientes:
                print("         virsh domifaddr %s --source agent" % vm, file=err)
                vista = o.ip_vista.get(vm)
                if vista:
                    esperada = o.ip_esperada.get(vm)
                    if esperada and vista != esperada:
                        print("         (%s responde en %s y no en la IP fija %s: la configuración "
                              "de red no se ha aplicado)" % (vm, vista, esperada), file=err)
                    else:
                        print("         (%s ya responde en %s; cloud-init sigue trabajando)"
                              % (vm, vista), file=err)
            print("       Si no responde, entre por consola: virsh console NOMBRE", file=err)
            return False

        if sys.stdout.isatty():
            sys.stdout.write("\r  … %ds  (esperando: %s)" % (transcurrido, " ".join(pendientes)))
            sys.stdout.flush()
        time.sleep(o.esperas["POLL_SECS"])


def esperar_configuradas(o, vms):
    """esperar_maquinas, para las máquinas o los nodos que se entregan: si al final
    no consta que hayan quedado bien, fallar_si_incompletas lo dice (error 72)."""
    o.esperadas = list(vms)
    terminadas = esperar_maquinas(o, vms)
    # Lo que pasa después (se apaga tras el reinicio en frío, otra orden la
    # elimina) ya no es de la configuración
    o.paradas_en_espera = {vm: o.paradas[vm] for vm in vms if vm in o.paradas}
    o.sustituidas_en_espera = {vm for vm in vms if vm in o.sustituidas}
    return terminadas


def por_que_incompleta(o, vm):
    """Por qué no consta que una máquina esperada haya quedado bien configurada,
    o None si consta (o se da por terminada sin poder consultar cloud-init)."""
    if vm in o.sustituidas_en_espera:
        return "otra orden la ha eliminado y vuelto a crear con el mismo nombre"
    if o.paradas_en_espera.get(vm) == "eliminada":
        return "se ha eliminado durante la espera"
    if o.paradas_en_espera.get(vm) == "apagada":
        return "se ha apagado antes de terminar de configurarse"
    if not o.estado_ci.get(vm):
        return "no ha terminado de configurarse en %ds" % o.esperas["WAIT_TIMEOUT"]
    if o.estado_ci[vm] == "error":
        return "cloud-init ha terminado con errores"
    if o.examen and vm not in o.con_instantanea:
        return nota_nodo(o, vm)     # la misma que en el resumen
    return None


def fallar_si_incompletas(o):
    """Error 72, al final y con el resumen ya mostrado, si alguna máquina esperada
    no consta que haya quedado bien configurada. Lo creado se conserva: los avisos
    de la espera ya dicen qué hacer con cada una."""
    motivos = [(vm, por_que_incompleta(o, vm)) for vm in o.esperadas]
    motivos = [(vm, m) for vm, m in motivos if m]
    if not motivos:
        return
    varias = len(motivos) > 1
    msg = ("La orden ha terminado, pero no consta que estas máquinas hayan quedado bien "
           "configuradas:" if varias else
           "La orden ha terminado, pero no consta que esta máquina haya quedado bien configurada:")
    msg += "".join("\n  %s: %s" % (vm, m) for vm, m in motivos)
    # La carga solo explica las que no han terminado a tiempo
    lentas = [vm for vm, _ in motivos if not o.estado_ci.get(vm)
              and vm not in o.paradas_en_espera and vm not in o.sustituidas_en_espera]
    carga = nota_carga() if lentas else ""
    if carga:
        msg += "\n%s:\npuede que %ssolo necesite%s más tiempo." % (
            carga, "" if len(lentas) == len(motivos) else " y ".join(lentas) + " ",
            "n" if len(lentas) > 1 else "")
    msg += "\nQué hacer con cada una está en los avisos de arriba."
    # diagnosis, de las que siguen encendidas (no de las paradas ni eliminadas), y
    # solo sin --prefijo: diagnosis busca la máquina con el usuario delante
    a_examinar = [vm[len(o.prefijo_dominio) + 1:] for vm, _ in motivos if vm not in o.paradas]
    if a_examinar and not prefijo_en_orden(o):
        msg += " Para examinarla%s por dentro:" % ("s" if len(a_examinar) > 1 else "")
        msg += "".join("\n  %s diagnosis %s" % (nombre_programa(), m) for m in a_examinar)
    fallar(72, msg)


def apagar_maquina(o, vm):
    """Apaga una máquina de forma limpia y espera a que esté parada. False si no
    se ha apagado en SHUTDOWN_TIMEOUT."""
    virsh("shutdown", vm)
    return esperar_apagada(o, vm)


def esperar_apagada(o, vm):
    """Espera a que una máquina esté parada (a quien ya se le ha pedido apagarse)."""
    inicio = ahora()
    while True:
        if virsh_salida("domstate", vm).rstrip("\n") == "shut off":
            return True
        if ahora() - inicio >= o.esperas["SHUTDOWN_TIMEOUT"]:
            return False
        time.sleep(2)


# Reinicio en frío al terminar
#
# Con --cloud-init, virt-install arranca la máquina con una definición "de
# instalación" que tiene on_reboot=destroy: cuenta con estar él presente en el
# primer reinicio para volver a arrancarla con la definición definitiva
# (on_reboot=restart). Como se lanza con --noautoconsole, termina enseguida y
# nadie hace ese segundo arranque: el primer 'reboot' dentro de la máquina la
# apagaría. Y una instantánea tomada en caliente guardaría ese on_reboot=destroy,
# así que el problema volvería al revertirla.
#
# Apagándola y arrancándola desde fuera, pasa a ejecutarse con la definición
# persistente, que es la buena. Solo se hace cuando cloud-init ya ha terminado:
# antes lo interrumpiría.

def aviso_on_reboot(vms):
    """Aviso para cuando no se ha podido (o no se debía) reiniciar."""
    err = sys.stderr
    print("AVISO: tras crearlas, estas máquinas se apagan en su primer reinicio: %s"
          % " ".join(vms), file=err)
    print("       Cuando terminen de configurarse, apáguelas y arránquelas desde fuera:", file=err)
    print("         virsh shutdown NOMBRE   (y, cuando esté apagada)   virsh start NOMBRE", file=err)
    print("       Hágalo antes de tomar instantáneas.", file=err)


def aviso_sin_terminar(o, vms):
    """Lo que hay que hacer con las que no han terminado. Si se han apagado, la
    configuración puede haberse quedado a medias, y arrancarlas no la completa.
    Con las eliminadas no hay nada que hacer."""
    encendidas = [vm for vm in vms if vm not in o.paradas]
    apagadas = [vm for vm in vms if o.paradas.get(vm) == "apagada"]
    if encendidas:
        aviso_on_reboot(encendidas)
    if apagadas:
        err = sys.stderr
        print("AVISO: puede que estas máquinas hayan quedado a medio configurar: %s"
              % " ".join(apagadas), file=err)
        if o.cluster:
            print("       Lo más seguro es repetir la orden%s. OJO: elimina y vuelve a crear"
                  % ("" if o.examen else " añadiendo --limpiar"), file=err)
            print("       los %d nodos, no solo esos." % len(CLUSTER_NODOS), file=err)
            if not o.base_opt and not o.examen:
                print("       Para aprovechar la imagen base, que está bien, añada también: "
                      "--base %s" % os.path.basename(disco_base_cluster(o)), file=err)
        else:
            print("       Lo más seguro es crearla de nuevo: repita la orden añadiendo --limpiar.",
                  file=err)
        print("       Si vuelve a pasar, avise a su profesor con este mensaje.", file=err)


def nota_de_parada(o, vm):
    """Para el resumen y la ficha: "" si la máquina no se ha parado."""
    if vm not in o.paradas:
        return ""
    if o.paradas[vm] == "eliminada":
        return "eliminada mientras se creaba"
    if o.estado_ci.get(vm):
        return "apagada (arránquela con: virsh start %s)" % vm
    return "se apagó durante la espera; puede estar a medio configurar"


def ha_respondido(o, vm, ip):
    """¿Es ip, lo que da el agente, la de la máquina ya arrancada (con su IP fija,
    si la tiene)? Si es así, la apunta."""
    if not ip or (o.ip_esperada.get(vm) and ip != o.ip_esperada[vm]):
        return False
    o.ips_detectadas[vm] = ip
    return True


def esperar_respuesta(o, vms):
    """Espera a que respondan las máquinas que se acaban de arrancar. Devuelve las
    que no lo han hecho en WAIT_TIMEOUT; las que se han apagado o eliminado
    mientras tanto no: quedan en o.paradas, con su aviso."""
    inicio = ahora()
    pendientes = list(vms)
    while pendientes:
        restantes = []
        for vm in pendientes:
            ip = obtener_ip_agente(vm)
            if ha_respondido(o, vm, ip):
                continue
            if not ip and se_ha_parado(o, vm):
                print("AVISO: %s" % (vm + " ya no existe: se ha eliminado."
                                     if o.paradas[vm] == "eliminada" else
                                     "%s se ha apagado después de volver a arrancarla. Arránquela "
                                     "con: virsh start %s" % (vm, vm)), file=sys.stderr)
            else:
                restantes.append(vm)
        pendientes = restantes
        if not pendientes or ahora() - inicio >= o.esperas["WAIT_TIMEOUT"]:
            break
        time.sleep(o.esperas["POLL_SECS"])
    return pendientes


# A veces una máquina se queda colgada en ese arranque. Apagarla a la fuerza y
# arrancarla otra vez no pone nada en peligro: cloud-init ya ha terminado, y está
# recién creada. Una sola vez, y solo si el agente no da ninguna IP: la que responde
# con otra IP no está colgada, y volver a arrancarla no lo arregla.

def arrancar_a_la_fuerza(o, vm):
    """Apaga a la fuerza y arranca una máquina. False si no ha arrancado; si por
    eso queda apagada, o ya no existe, está en o.paradas, con su aviso."""
    # El tiempo de procesador dice si estaba parada o trabajando. Es solo para el
    # registro: que virsh no lo dé no impide seguir
    try:
        estado = " ".join(virsh_salida("domstats", vm, "--state", "--cpu-total").split())
    except LibvirtNoContesta:
        estado = ""
    registrar("%s no responde tras arrancarla: %s" % (vm, estado or "virsh no da su estado"))
    virsh("destroy", vm)
    codigo, _, errores = virsh("start", vm)
    if codigo == 0:
        return True
    registrar("%s no arranca: %s" % (vm, errores.strip()))
    if se_ha_parado(o, vm):
        err = sys.stderr
        if o.paradas[vm] == "eliminada":
            print("AVISO: %s ya no existe: se ha eliminado." % vm, file=err)
            return False
        print("AVISO: %s ha quedado apagada: no se ha podido volver a arrancar." % vm, file=err)
        for linea in lineas_no_vacias(errores):
            print("       %s" % linea, file=err)
        print("       Inténtelo más tarde con: virsh start %s" % vm, file=err)
    return False


def volver_a_arrancar(o, vms):
    """Apaga a la fuerza y arranca las máquinas que no responden. Devuelve (las que
    hay que volver a esperar, las demás que siguen sin responder). La que queda
    apagada porque no arranca está en o.paradas, con su aviso."""
    otra_vez, resto = [], []
    for vm in vms:
        if sustituida(o, vm):
            continue
        ip = obtener_ip_agente(vm)
        if ha_respondido(o, vm, ip):    # justo al agotarse la espera
            continue
        if ip:
            resto.append(vm)
            continue
        print("AVISO: %s no responde %ds después de arrancarla: se apaga a la fuerza y se\n"
              "       vuelve a arrancar." % (vm, o.esperas["WAIT_TIMEOUT"]), file=sys.stderr)
        try:
            if arrancar_a_la_fuerza(o, vm):
                otra_vez.append(vm)
            elif vm not in o.paradas:       # tampoco se ha podido apagar
                resto.append(vm)
        except LibvirtNoContesta as e:      # con esta: las demás siguen su camino
            registrar("%s: %s" % (vm, e.mensaje))
            resto.append(vm)
    return otra_vez, resto


def reiniciar_en_frio(o, vms):
    vms = [vm for vm in vms if not sustituida(o, vm)]
    if not vms:
        return []
    print("→ Apagando y volviendo a arrancar %d máquina(s), para que usen su configuración "
          "definitiva…" % len(vms))
    for vm in vms:
        virsh("shutdown", vm)
    arrancadas, fallidas = [], []
    for vm in vms:
        if esperar_apagada(o, vm) and virsh_ok("start", vm):
            arrancadas.append(vm)
        else:
            fallidas.append(vm)

    pendientes = esperar_respuesta(o, arrancadas)
    if pendientes:
        otra_vez, resto = volver_a_arrancar(o, pendientes)
        pendientes = resto + esperar_respuesta(o, otra_vez)
    if pendientes:
        print("AVISO: no han vuelto a responder en %ds: %s"
              % (o.esperas["WAIT_TIMEOUT"], " ".join(pendientes)), file=sys.stderr)
        print("       Compruebe su estado con: virsh list --all", file=sys.stderr)

    for vm in arrancadas:
        if vm in o.paradas:
            continue
        if on_reboot_vivo(vm) != "restart":
            fallidas.append(vm)
        elif vm not in pendientes:      # de las que no responden ya ha salido el aviso
            print(("✔ %s reiniciada con su configuración definitiva." if o.examen else
                   "✔ %s reiniciada: ya puede reiniciarla desde dentro y tomar instantáneas.")
                  % vm)
    if fallidas:
        aviso_on_reboot(fallidas)
    # Las que han vuelto a arrancar bien y responden
    return [vm for vm in arrancadas
            if vm not in o.paradas and vm not in fallidas and vm not in pendientes]


# Entrega de --examen-glusterfs: apagadas y con una instantánea
#
# Tras el reinicio en frío (ya con la definición persistente y respondiendo),
# se apagan y se toma de cada una la instantánea estado_inicial. Apagada, la
# instantánea es interna a sus discos qcow2 y guarda la definición persistente
# (on_reboot=restart): al revertirla, la máquina queda como recién creada y
# apagada. Se dejan apagadas. Si la definición persistente aún tiene la ISO de
# cloud-init, no se toma: al revertirla fallaría (fallo S1 de la FAQ).

INSTANTANEA_INICIAL = "estado_inicial"


def apagar_con_instantanea(o, vms):
    """--examen-glusterfs: apaga los nodos y toma de cada uno la instantánea
    inicial, con el medio de cloud-init ya expulsado (si no, revertirla
    fallaría). Lo que no se consigue en un nodo no para a los demás: queda en
    o.notas_entrega, con la orden para hacerlo a mano."""
    vms = [vm for vm in vms if not sustituida(o, vm)]
    if not vms:
        return
    print("→ Apagando %d máquina(s) y tomando de cada una la instantánea %s…"
          % (len(vms), INSTANTANEA_INICIAL))
    for vm in vms:
        virsh("shutdown", vm)
    err = sys.stderr
    for vm in vms:
        if not esperar_apagada(o, vm):
            o.notas_entrega[vm] = "encendida y sin la instantánea %s" % INSTANTANEA_INICIAL
            print("AVISO: %s no se ha apagado en %ds: sigue encendida y sin la instantánea."
                  % (vm, o.esperas["SHUTDOWN_TIMEOUT"]), file=err)
            print("       Apáguela (virsh shutdown %s) y, ya apagada, tómela usted:" % vm, file=err)
            print("         virsh snapshot-create-as %s %s --atomic" % (vm, INSTANTANEA_INICIAL),
                  file=err)
            continue
        unidad = cloudinit_unidad(vm)
        if unidad:
            virsh("change-media", vm, unidad, "--eject", "--config")
            if cloudinit_unidad(vm):
                o.notas_entrega[vm] = "apagada, pero sin la instantánea %s" % INSTANTANEA_INICIAL
                print("AVISO: %s está apagada, pero no se toma su instantánea: sigue enganchada la"
                      % vm, file=err)
                print("       ISO de cloud-init (unidad %s), y al revertirla fallaría. Quítela y"
                      % unidad, file=err)
                print("       tómela usted:", file=err)
                print("         virsh change-media %s %s --eject --config" % (vm, unidad), file=err)
                print("         virsh snapshot-create-as %s %s --atomic"
                      % (vm, INSTANTANEA_INICIAL), file=err)
                continue
        o.expulsados.add(vm)
        codigo, _, errores = virsh("snapshot-create-as", vm, INSTANTANEA_INICIAL,
                                   "--description", "Recién creada por ssoo-us provision %s"
                                   % OPCION_EXAMEN, "--atomic")
        if codigo == 0:
            o.con_instantanea.append(vm)
            print("✔ %s apagada, con la instantánea %s." % (vm, INSTANTANEA_INICIAL))
        else:
            o.notas_entrega[vm] = "apagada, pero sin la instantánea %s" % INSTANTANEA_INICIAL
            print("AVISO: %s está apagada, pero no se ha podido tomar su instantánea:" % vm,
                  file=err)
            for linea in lineas_no_vacias(errores):
                print("       %s" % linea, file=err)
            print("       La máquina está bien. Si quiere la instantánea, tómela usted:", file=err)
            print("         virsh snapshot-create-as %s %s --atomic" % (vm, INSTANTANEA_INICIAL),
                  file=err)
