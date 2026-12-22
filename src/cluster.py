# --- provision: infraestructura GlusterFS (boletín 2, epígrafe 2.4) -----------------
#
# Dos fases, las mismas que describe el boletín, pero todo con cloud-init:
#
#   Fase 1  Base gluster-base.qcow2: por defecto, una copia COW de la imagen
#           cloud de Ubuntu (la misma que SERVER1); con --imagen ubuntu-base,
#           una copia de ubuntu-base.qcow2, como en la construcción manual
#           (apartado 2.4 b). Se arranca con glusterfs-server instalado,
#           glusterd habilitado y el machine-id vacío; se espera a que termine,
#           se apaga y se elimina su dominio conservando el disco.
#   Fase 2  Cada nodo es una copia COW de ese disco con sus discos extra
#           conectados desde el primer arranque. Un instance-id nuevo hace que
#           cloud-init lo personalice: IP fija, /etc/hosts, discos xfs
#           montados. Los nodos arrancan en paralelo y se espera a todos.


def disco_base_cluster(o):
    """Disco de la imagen base del clúster: la que se construye en la fase 1 o,
    con --base, una que ya existe en el silo."""
    if o.base_opt:
        return o.silo + "/" + o.base_opt
    return o.silo + "/" + disco_de(o, CLUSTER_BASE)


def discos_extra_nodo(o, host):
    return discos_extra(o, host, o.unidades_cluster)


def texto_discos_montados(o):
    """«vdb, vdc y vdd en xfs, montados en /gluster1 /gluster2 /gluster3»."""
    n = len(CLUSTER_MONTAJES)
    u = o.unidades_cluster[:n]
    return "%s y %s en xfs, montados en %s" % (", ".join(u[:-1]), u[-1],
                                                " ".join(CLUSTER_MONTAJES))


def texto_discos_sin_formatear(o):
    """«; vde..vdh sin formatear» (nada si solo están los que se montan)."""
    n = len(CLUSTER_MONTAJES)
    u = o.unidades_cluster
    if len(u) == n + 1:
        return "; %s sin formatear" % u[n]
    if len(u) > n + 1:
        return "; %s..%s sin formatear" % (u[n], u[-1])
    return ""


def calcular_ips_cluster(o):
    """IPs de los nodos (.10, .11, ...) dentro de la red."""
    o.cluster_ips = [entero_a_ip(o.red.red_entera + o.cluster_ip_inicial + i)
                     for i in range(len(CLUSTER_NODOS))]


def objetivos_cluster(o):
    """Todo lo que crea el clúster."""
    o.obj_dominios, o.obj_ficheros = [], []
    if not o.base_opt:
        o.obj_dominios.append("%s-%s" % (o.prefijo_dominio, CLUSTER_BASE))
        o.obj_ficheros.append(o.silo + "/" + disco_de(o, CLUSTER_BASE))
        o.obj_ficheros.append(disco_provisional(o.silo + "/" + disco_de(o, CLUSTER_BASE)))
    for host in CLUSTER_NODOS:
        o.obj_dominios.append("%s-%s" % (o.prefijo_dominio, host))
        o.obj_ficheros.append(o.silo + "/" + disco_de(o, host))
        o.obj_ficheros += discos_extra_nodo(o, host)


def mostrar_plan_cluster(o):
    base_vm = "%s-%s" % (o.prefijo_dominio, CLUSTER_BASE)
    base_disco = disco_base_cluster(o)

    print("→ MODO SIMULACIÓN (--dry-run): no se creará nada.")
    print()
    print("✔ Validaciones superadas.")
    print("    Usuario : %s" % o.usuario)
    if o.prefijo_opt:
        print("    Prefijo : %s (sustituye al usuario en los dominios y en los discos)"
              % o.prefijo_opt)
    print("    Red     : %s (pasarela %s, prefijo /%d)" % (o.red.nombre, o.red.pasarela,
                                                         o.red.prefijo))
    print("    Nodos   :")
    for nodo, ip in zip(CLUSTER_NODOS, o.cluster_ips):
        print("      %s-%s  →  %s" % (o.prefijo_dominio, nodo, ip))
    print("    Sistema : %s; variante %s" % (descripcion_imagen(o.imagen), o.os_variant))
    print("    Recursos: %d MB y %d vCPU por máquina" % (o.ram_mb, o.vcpus))
    avisar_imagen_falta(o)
    print()

    if o.base_opt:
        print("Fase 1: se omite. Los nodos partirán de la imagen que ya existe: %s"
              % os.path.basename(base_disco))
    else:
        print("Fase 1: base GlusterFS")
        print("    Máquina %s con disco %s (%s, %s)." % (
            base_vm, os.path.basename(base_disco), origen_disco_principal(o, o.base_img),
            o.tam_disco))
        print("    Instala glusterfs-server (y las herramientas para formatear en xfs), "
              "habilita glusterd, vacía el machine-id.")
        print("    Al terminar se apaga y se elimina el dominio; el disco se conserva como "
              "respaldo.")
        generar_cloudinit(o, base_vm, CLUSTER_BASE, "", "gluster")
        construir_comando(o, base_vm, o.ram_mb, o.vcpus, [base_disco])
        print("    Ficheros cloud-init en %s/" % o.workdir)
        print("    Comando:")
        for linea in texto_comando(o):
            print("    " + linea)
    print()

    print("Fase 2: %d nodos, cada uno con %d discos extra de %s"
          % (len(CLUSTER_NODOS), len(o.unidades_cluster), TAM_DISCO_EXTRA))
    print("    %s%s." % (texto_discos_montados(o), texto_discos_sin_formatear(o)))
    if o.examen:
        print("    %s, además, instala Podman al crearse (apt install %s)."
              % (NODO_PODMAN, PAQUETE_PODMAN))
    comando_primero = []
    for i, (host, ip) in enumerate(zip(CLUSTER_NODOS, o.cluster_ips)):
        vm = "%s-%s" % (o.prefijo_dominio, host)
        generar_cloudinit(o, vm, host, ip, "nodo")
        print("    %s: disco %s (COW de %s), IP %s, cloud-init en %s/"
              % (vm, disco_de(o, host), os.path.basename(base_disco), ip, o.workdir))
        if i == 0:
            construir_comando(o, vm, o.ram_mb, o.vcpus,
                              [o.silo + "/" + disco_de(o, host)] + discos_extra_nodo(o, host))
            comando_primero = texto_comando(o)
    print()
    print("    Comando del primer nodo (los demás son iguales, con su nombre, IP y discos):")
    for linea in comando_primero:
        print("    " + linea)
    print()
    print("Al terminar cloud-init en los nodos, se expulsaría su medio y se apagarían y se")
    print("volverían a arrancar, para que se ejecuten con su configuración definitiva.")
    if o.examen:
        print("Después se apagarían y se tomaría de cada uno la instantánea %s; se"
              % INSTANTANEA_INICIAL)
        print("quedarían apagados.")
    print()
    print("No se ha creado ni modificado ninguna máquina, disco ni red.")


def quitar_dominio_creado(o, dominio):
    """Quita un dominio del registro de creados (cuando se elimina a propósito)."""
    o.dominios_creados = [d for d in o.dominios_creados if d != dominio]


def crear_base_gluster(o, vm, host, disco):
    """Base GlusterFS: crea la máquina, espera a que cloud-init termine, la
    apaga y elimina el dominio. Queda solo el disco, listo para hacer copias
    COW. Es lo que describen los apartados 2.4 a) y b) del boletín 2, y lo usan
    tanto --glusterfs como la fase 1 de --gluster-cluster. Si ya hay una base
    con ese nombre (--limpiar la eliminará cuando esta esté lista), se construye
    en un disco provisional; con ella lista, se elimina lo que --limpiar dejó
    para ese momento y el disco pasa a su nombre."""
    # Si la anterior está entre lo que se va a eliminar, el nombre es el provisional
    # aunque en este momento ya no exista: con el definitivo se eliminaría la nueva
    nueva = (disco_provisional(disco) if disco in o.eliminar_con_la_base[1]
             or os.path.lexists(disco) else disco)
    crear_maquina(o, vm, host, "", "gluster", nueva, o.base_img)
    if o.uuids.get(vm):
        # Mientras esta máquina exista, su disco no vale como base (es_base_a_medias)
        escribir_privado(marca_de_base(o, vm), o.uuids[vm] + "\n")

    # Para una base no vale «se da por terminada»: si no se puede consultar
    # cloud-init, se sigue esperando hasta agotar el tiempo
    o.exigir_estado_ci = True
    lista = esperar_maquinas(o, [vm], limite=o.esperas["WAIT_TIMEOUT_BASE"])
    o.exigir_estado_ci = False
    if vm in o.paradas:
        fallar(70, "La máquina '%s' se ha %s antes de que constara que cloud-init había\n"
                   "terminado, así que no puede servir de base. Vuelva a intentarlo; si se repite, "
                   "avise\na su profesor."
               % (vm, "apagado" if o.paradas[vm] == "apagada" else "eliminado"))
    if not lista:
        fallar(70, "No se ha podido confirmar que cloud-init haya terminado en '%s' en %ds.\n"
                   "Sin esa confirmación no puede servir de base. %s"
               % (vm, o.esperas["WAIT_TIMEOUT_BASE"], consejo_carga()))

    if o.estado_ci.get(vm) != "done":
        # Se conserva la máquina para poder examinarla
        creacion_completada(o)
        if o.no_root:
            acceso = "ssh administrador@%s    (con su clave)" % o.ips_detectadas.get(vm, "IP")
        else:
            acceso = "virsh console %s    (root, contraseña %s)" % (vm, PASS_CONSOLA)
        fallar(71, "cloud-init ha terminado con errores en '%s' (probablemente al instalar\n"
                   "glusterfs-server). Las copias heredarían el problema, así que se detiene "
                   "aquí.\nLa máquina se conserva para que pueda examinarla:\n"
                   "  %s\n  y dentro: cloud-init status --long\n"
                   "Cuando termine, repita el comando%s, o elimínela usted:\n"
                   "  virsh destroy %s; %s; rm %s"
               % (vm, acceso, "" if o.examen else " añadiendo --limpiar", vm, orden_undefine(vm),
                  nueva))

    print("→ Apagando '%s'…" % vm)
    if not apagar_maquina(o, vm):
        fallar(70, "La máquina '%s' no se ha apagado en %ds.\n"
                   "Se deshace lo creado en esta ejecución. %s\nSi el dominio siguiera "
                   "ahí: virsh destroy %s; %s"
               % (vm, o.esperas["SHUTDOWN_TIMEOUT"], consejo_carga(), vm, orden_undefine(vm)))

    # El dominio sobra: el disco se queda como respaldo de las copias
    codigo, _, errores = virsh("undefine", vm, *OPCIONES_UNDEFINE)
    if codigo != 0:
        sys.stderr.write(errores)
        raise FalloInesperado(codigo)
    quitar_dominio_creado(o, vm)

    # A partir de aquí la base ya vale: si falla lo siguiente (también al
    # eliminar lo anterior), se conserva
    quitar_disco_creado(o, nueva)
    o.base_conservada = nueva
    borrar_si_existe(marca_de_base(o, vm))

    # Con la base lista, lo que había antes (--limpiar) ya se puede eliminar
    comprobar_aplazado(o)
    dominios, ficheros = o.eliminar_con_la_base
    if dominios or ficheros:
        print("→ Base lista; se elimina lo que había antes:")
        eliminar_elementos(o, list(dominios), list(ficheros))
    if nueva != disco:
        if os.path.lexists(disco):
            fallar(21, "El disco %s ya existe: lo ha creado otra orden mientras se ejecutaba "
                       "esta.\nNo se ha tocado. Compruébelo con: %s --listar"
                   % (disco, orden_provision()))
        os.rename(nueva, disco)
        o.base_conservada = disco
    print("✔ Base lista: %s (el dominio '%s' se ha eliminado; el disco se conserva)."
          % (os.path.basename(disco), vm))


def anotar_sin_instantanea(o, nodos):
    """--examen-glusterfs: por qué no tiene la instantánea cada nodo que no pasó por
    apagar_con_instantanea (espera agotada, no volvió a responder, no se pudo
    reiniciar...). Lo que importa es cómo ha quedado: encendido o apagado."""
    for vm in nodos:
        if vm in o.con_instantanea or vm in o.notas_entrega or vm in o.paradas:
            continue
        apagada = virsh_salida("domstate", vm).strip() == "shut off"
        o.notas_entrega[vm] = "%s y sin la instantánea %s" % (
            "apagada" if apagada else "encendida", INSTANTANEA_INICIAL)


def nota_nodo(o, vm):
    """Lo que se dice de un nodo en el resumen: "" si todo ha ido bien."""
    nota = nota_de_parada(o, vm)
    if not o.examen or vm in o.con_instantanea or o.paradas.get(vm) == "eliminada":
        return nota
    if nota:
        return "%s; sin la instantánea %s" % (nota, INSTANTANEA_INICIAL)
    return o.notas_entrega.get(vm, "sin la instantánea %s" % INSTANTANEA_INICIAL)


def linea_podman(o):
    """--examen-glusterfs: la línea del resumen sobre Podman, o None si ese nodo
    se ha eliminado. Solo se da por instalado si consta que cloud-init terminó
    bien en él (si falla apt, informa de errores; si no se pudo consultar o no
    terminó a tiempo, no consta)."""
    vm = "%s-%s" % (o.prefijo_dominio, NODO_PODMAN)
    if o.paradas.get(vm) == "eliminada":
        return None
    if o.estado_ci.get(vm) == "done":
        return "Podman       : instalado en %s" % NODO_PODMAN
    return ("Podman       : en %s, sin confirmar (no consta que cloud-init haya terminado\n"
            "               bien en él); compruébelo dentro con: %s --version"
            % (NODO_PODMAN, PAQUETE_PODMAN))


def resumen_entrega_examen(o):
    """--examen-glusterfs: cómo quedan los nodos, cómo arrancarlos y cómo volver
    a dejarlos como recién creados."""
    con = [host for host in CLUSTER_NODOS
           if "%s-%s" % (o.prefijo_dominio, host) in o.con_instantanea]
    if len(con) == len(CLUSTER_NODOS):
        print("Estado       : apagados, cada uno con la instantánea %s (recién creado)"
              % INSTANTANEA_INICIAL)
    elif con:
        print("Estado       : %d de los %d nodos, apagados y con la instantánea %s; los"
              % (len(con), len(CLUSTER_NODOS), INSTANTANEA_INICIAL))
        print("               demás, sin ella (mire su nota)")
    else:
        print("Estado       : ningún nodo tiene la instantánea %s (mire la nota de cada uno)"
              % INSTANTANEA_INICIAL)
    print()
    print("Para arrancarlos:")
    print("  for n in %s; do virsh start %s-$n; done"
          % (" ".join(CLUSTER_NODOS), o.prefijo_dominio))
    if con:
        print()
        print("Para volver a dejarlos como recién creados, sin construirlos de nuevo (se pierde")
        print("lo que haya hecho en ellos; si están encendidos, se apagan), y después")
        print("arrancarlos como arriba:")
        print("  for n in %s; do virsh snapshot-revert %s-$n %s; done"
              % (" ".join(con), o.prefijo_dominio, INSTANTANEA_INICIAL))
    if len(con) < len(CLUSTER_NODOS):
        print()
        print("Para tenerla en todos, lo más seguro es repetir la orden (elimina los %d nodos"
              % len(CLUSTER_NODOS))
        print("y los vuelve a crear):")
        print("  %s" % orden_ejecutada(o))


def print_summary_cluster(o):
    base_disco = disco_base_cluster(o)
    print("-------------------------------------------")
    print("Infraestructura GlusterFS creada (%s)"
          % (OPCION_EXAMEN if o.examen else "boletín 2, epígrafe 2.4"))
    print()
    print("Red          : %s" % o.red.nombre)
    print("Nodos        :")
    for host, ip_fija in zip(CLUSTER_NODOS, o.cluster_ips):
        vm = "%s-%s" % (o.prefijo_dominio, host)
        nota = nota_nodo(o, vm)
        print("  %-28s %-16s hostname %s%s" % (vm, o.ips_detectadas.get(vm) or ip_fija, host,
                                               "  OJO: " + nota if nota else ""))
    print("RAM / vCPUs  : %d MB / %d por nodo" % (o.ram_mb, o.vcpus))
    print("Sistema      : %s" % descripcion_imagen(o.imagen))
    print("Discos       : %s..%s (%d × %s) en cada nodo" % (
        o.unidades_cluster[0], o.unidades_cluster[-1], len(o.unidades_cluster), TAM_DISCO_EXTRA))
    print("               %s%s" % (texto_discos_montados(o), texto_discos_sin_formatear(o)))
    print("GlusterFS    : glusterfs-server instalado y glusterd habilitado en todos")
    print("/etc/hosts   : con los %d nombres, en todos" % len(CLUSTER_NODOS))
    if o.examen:
        podman = linea_podman(o)
        if podman:
            print(podman)
        resumen_entrega_examen(o)
    print()
    print("Acceso (igual en todos los nodos, con la IP de cada uno):")
    vm = "%s-%s" % (o.prefijo_dominio, CLUSTER_NODOS[0])
    bloque_acceso(o, vm, o.ips_detectadas.get(vm) or o.cluster_ips[0])
    print()
    print("IMPORTANTE: no borre %s." % base_disco)
    print("            Los discos de los %d nodos dependen de él." % len(CLUSTER_NODOS))
    print()
    # Con --base, la imagen no es de esta infraestructura: solo los nodos
    print("Para eliminar la infraestructura entera (nodos%s):"
          % ("" if o.base_opt else " e imagen base"))
    print("  %s %s--eliminar %s%s" % (orden_provision(), prefijo_en_orden(o), " ".join(CLUSTER_NODOS),
                                     "" if o.base_opt else " " + CLUSTER_BASE))
    print("-------------------------------------------")


def ejecutar_cluster(o):
    """--gluster-cluster: la base GlusterFS (salvo con --base) y los nodos con
    sus discos; después (salvo con --no-wait) espera a que cloud-init termine,
    expulsa el medio de los que terminaron, los reinicia en frío y da el
    resumen. Con --examen-glusterfs, además, los apaga y les toma la
    instantánea inicial. Con --dry-run solo muestra el plan."""
    base_vm = "%s-%s" % (o.prefijo_dominio, CLUSTER_BASE)
    base_disco = disco_base_cluster(o)

    # Antes de la confirmación, para que pueda dejarlo para otro momento
    if not o.dry_run:
        avisar_carga()
    comprobar_conflictos(o)
    if o.dry_run:
        mostrar_plan_cluster(o)
        return

    # Fase 1: base
    if o.base_opt:
        print("═══ Fase 1 de 2: se omite; los nodos parten de %s ═══" % os.path.basename(base_disco))
    else:
        print("═══ Fase 1 de 2: base GlusterFS (%s) ═══" % base_vm)
        crear_base_gluster(o, base_vm, CLUSTER_BASE, base_disco)
    print()

    # Fase 2: nodos
    print("═══ Fase 2 de 2: %d nodos ═══" % len(CLUSTER_NODOS))
    nodos = []
    for host, ip in zip(CLUSTER_NODOS, o.cluster_ips):
        vm = "%s-%s" % (o.prefijo_dominio, host)
        print("── %s (%s)" % (vm, ip))
        crear_maquina(o, vm, host, ip, "nodo", o.silo + "/" + disco_de(o, host), base_disco,
                      discos_extra_nodo(o, host))
        nodos.append(vm)
    creacion_completada(o)
    print("✔ Los %d nodos están creados y arrancando." % len(nodos))
    print("-------------------------------------------")

    if o.no_wait:
        print("Omitiendo la espera (--no-wait activo).")
        print("NOTA: los nodos siguen configurándose por dentro (discos xfs, /etc/hosts...).")
        print("      No se expulsa el medio de cloud-init ni se reinician en frío.")
        aviso_on_reboot(nodos)
    else:
        if o.examen:
            # server4 instala Podman con apt: darlo por terminado sin saberlo
            # podría cortar la instalación con el reinicio en frío
            o.exigir_estado_ci_de.add("%s-%s" % (o.prefijo_dominio, NODO_PODMAN))
        esperar_configuradas(o, nodos)
        listos = [vm for vm in nodos if o.estado_ci.get(vm)]
        sin_terminar = [vm for vm in nodos if not o.estado_ci.get(vm)]
        for vm in listos:
            if not sustituida(o, vm):
                eject_cloudinit_media(o, vm)
        if listos:
            reiniciados = reiniciar_en_frio(o, listos)
            if o.examen:
                apagar_con_instantanea(o, reiniciados)
        if sin_terminar:
            aviso_sin_terminar(o, sin_terminar)
        if o.examen:
            anotar_sin_instantanea(o, nodos)

    # Sin ficha de los nodos que ya no existen
    existen = [(host, vm) for host, vm in zip(CLUSTER_NODOS, nodos)
               if o.paradas.get(vm) != "eliminada"]
    if not existen:
        return
    con_ficha(o, [(ruta_ficha(o, host), "del nodo %s de la infraestructura GlusterFS" % vm)
                  for host, vm in existen],
              print_summary_cluster)
    avisar_known_hosts(o, o.cluster_ips)
