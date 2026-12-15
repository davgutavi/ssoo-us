# --- provision: ver y eliminar lo que ya existe (--listar, --eliminar, --eliminar-todo)
#
# Todo parte de libvirt, no de los nombres: los discos de una máquina son los
# que dice «virsh domblklist» (solo los que están en el silo). Nunca se borra
# un disco que use otra máquina ni una imagen de la que dependan otras copias
# (ver filtrar_borrables en limpieza.py).
#
# Las llamadas a virsh y a qemu-img se hacen en el mismo orden que en
# ci-provision.sh: los tests de aceptación cuentan algunas, y la herramienta de
# equivalencia compara el registro entero.


def dominios_propios(o):
    """Dominios del usuario (o del prefijo): los que empiezan por PREFIJO- y
    tienen sus discos en el silo. Los nombres de dominio son de todo el
    servidor: con --prefijo, otro usuario podría tener uno que empiece igual."""
    propios = [d for d in dominios_del_servidor()
               if d.startswith(o.prefijo_dominio + "-") and dominio_en_silo(o, d)]
    return sorted(propios)


def discos_de_dominio(o, dominio):
    """Discos de un dominio que están en el silo (según su definición persistente)."""
    return [f for f in discos_persistentes(dominio, admitir_guion=True)
            if f.startswith(o.silo + "/")]


ESTADOS_DOMINIO = {"running": "en ejecución", "shut off": "apagada", "paused": "pausada",
                   "": "?"}


def estado_dominio(dominio):
    estado = virsh_salida("domstate", dominio).rstrip("\n")
    return ESTADOS_DOMINIO.get(estado, estado)


IP_FIJA_RE = re.compile(r"^ *- ([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)/[0-9]+$", re.M)


def ip_fija_de(o, dominio):
    """La IP fija con la que se creó la máquina (su cip-net.yaml en el silo), o ""."""
    datos = leer_bytes(os.path.join(o.silo, "cloudinit-" + dominio, "cip-net.yaml")) or b""
    encontrada = IP_FIJA_RE.search(datos.decode("utf-8", "replace"))
    return encontrada.group(1) if encontrada else ""


def ip_dominio(o, dominio):
    """IP de una máquina en ejecución: la que reporta el agente; si no, la del
    DHCP, y si no, la fija con la que se creó (con IP fija, ni el DHCP ni las
    tablas ARP la conocen, y el agente tarda en contestar al arrancar). «-» si
    no hay ninguna."""
    ip = obtener_ip_agente(dominio)
    if not ip:
        for linea in virsh_salida("domifaddr", dominio, "--source", "lease").split("\n"):
            campos = linea.split()
            if len(campos) >= 3 and campos[2] == "ipv4":
                ip = campos[3].split("/")[0] if len(campos) >= 4 else ""
                break
    return ip or ip_fija_de(o, dominio) or "-"


def respaldo_de(o, ruta):
    """Imagen de la que es copia un fichero (solo el nombre), o ""."""
    base = cargar_respaldos(o).get(ruta, "")
    return os.path.basename(base) if base else ""


def copias_de(o, ruta):
    """Copias del silo que dependen de un fichero: «a.qcow2, b.qcow2»."""
    return ", ".join(os.path.basename(c) for c in copias_directas(o, ruta))


def discos_sin_maquina(o):
    """Discos del silo (los qcow2 y la imagen cloud de Ubuntu, que es un .img)
    que no usa ninguna de las máquinas del usuario."""
    usados = set()
    for d in dominios_propios(o):
        usados.update(discos_de_dominio(o, d))
    candidatos = ficheros_del_silo(o, "*.qcow2")
    noble = o.silo + "/" + IMAGEN_NOBLE
    if os.path.isfile(noble):
        candidatos.append(noble)
    return [f for f in candidatos if f not in usados]


def rellenar(texto, ancho):
    """Rellena con espacios hasta ANCHO caracteres (no bytes: por las tildes)."""
    return texto + " " * (ancho - len(texto)) if len(texto) < ancho else texto


def descripcion_discos(o, discos):
    """«server1.qcow2 (copia de X) + N discos extra»."""
    if not discos:
        return "sin discos en el silo"
    desc = os.path.basename(discos[0])
    respaldo = respaldo_de(o, discos[0])
    if respaldo:
        desc += " (copia de %s)" % respaldo
    if len(discos) > 1:
        desc += " + %d discos extra" % (len(discos) - 1)
    return desc


def descripcion_disco_suelto(o, ruta):
    """Qué es un disco del silo que no usa ninguna máquina."""
    if ruta == o.silo + "/" + IMAGEN_NOBLE:
        return "imagen cloud de Ubuntu 24.04: de ella salen las máquinas (no la borre)"
    if ruta == o.silo + "/" + IMAGEN_DEBIAN:
        return "imagen cloud de Debian 12: de ella salen las máquinas (no la borre)"
    partes = []
    respaldo = respaldo_de(o, ruta)
    if respaldo:
        partes.append("copia de %s" % respaldo)
    dependientes = copias_de(o, ruta)
    if dependientes:
        partes.append("imagen base de: %s" % dependientes)
    return "; ".join(partes) or "disco suelto"


# --- --listar --------------------------------------------------------------------

def listar_maquinas(o):
    """--listar: las máquinas del alumno (estado, IP y discos) y los discos del
    silo que no usa ninguna."""
    cargar_respaldos(o)
    dominios = dominios_propios(o)
    if not dominios:
        print("No tiene máquinas (dominios que empiecen por %s-)." % o.prefijo_dominio)
    else:
        print("Máquinas %s-* (%d):" % (o.prefijo_dominio, len(dominios)))
        for d in dominios:
            estado = estado_dominio(d)
            ip = ip_dominio(o, d) if estado == "en ejecución" else "-"
            print("  %s %s %s %s" % (rellenar(d, 26), rellenar(estado, 13), rellenar(ip, 16),
                                     descripcion_discos(o, discos_de_dominio(o, d))))

    sueltos = discos_sin_maquina(o)
    if sueltos:
        print()
        print("Discos del silo sin máquina:")
        for f in sueltos:
            print("  %s %s" % (rellenar(os.path.basename(f), 26),
                              descripcion_disco_suelto(o, f)))


# --- --eliminar y --eliminar-todo -------------------------------------------------

class PlanEliminacion:
    """Lo que se eliminaría y lo que se conserva (con el motivo)."""

    def __init__(self):
        self.dominios = []
        self.ficheros = []
        self.dirs = []
        self.fichas = []
        self.conservados = []
        self.sin_nada = []
        # Lo de cada máquina (discos, cloud-init y ficha): si no se puede
        # eliminar la máquina, se conserva. De sus discos, los que no llevan su
        # nombre: --eliminar ya no los encontraría tras eliminarla a mano
        self.de_maquina = {}
        self.sin_su_nombre = {}
        # Tras ejecutar: las máquinas que no se han podido eliminar, con el
        # error de libvirt, y lo que se conserva por ellas
        self.fallidas = []
        self.conservar = set()

    def hay_algo(self):
        return bool(self.dominios or self.ficheros or self.dirs or self.fichas)


def planificar_eliminacion(o, nombres):
    """El plan para eliminar las máquinas indicadas por su nombre corto."""
    plan = PlanEliminacion()
    ficheros = []
    for m in nombres:
        vm = "%s-%s" % (o.prefijo_dominio, m)
        habia = False
        if virsh_ok("dominfo", vm) and not dominio_en_silo(o, vm):
            # Se llama como las tuyas, pero sus discos no están en tu silo
            plan.conservados.append("máquina %s: sus discos no están en su silo (no la ha "
                                    "creado este script para usted)" % vm)
            habia = True
        elif virsh_ok("dominfo", vm):
            plan.dominios.append(vm)
            habia = True
            plan.de_maquina[vm] = list(discos_de_dominio(o, vm))
            for f in plan.de_maquina[vm]:
                if f not in ficheros:
                    ficheros.append(f)
        lo_suyo = plan.de_maquina.get(vm, [])
        # También los discos que llevan su nombre aunque no estén conectados
        # (una imagen base hecha con --glusterfs, restos de otra ejecución)
        principal = o.silo + "/" + disco_de(o, m)
        extra = ficheros_del_silo(o, glob.escape("%s%s" % (o.prefijo_fichero, m)) + "-vd?.qcow2")
        if vm in plan.de_maquina:
            con_su_nombre = {os.path.realpath(f) for f in [principal] + extra}
            plan.sin_su_nombre[vm] = [f for f in lo_suyo
                                      if os.path.realpath(f) not in con_su_nombre]
        for f in [principal] + extra:
            if os.path.isfile(f):
                lo_suyo.append(f)
                if f not in ficheros:
                    ficheros.append(f)
                    habia = True
        for d in ("%s/cloudinit-%s" % (o.silo, vm), "%s/cloudinit-%s.dry-run" % (o.silo, vm)):
            if os.path.isdir(d):
                plan.dirs.append(d)
                lo_suyo.append(d)
                habia = True
        if es_ficha_nuestra(ruta_ficha(o, m)):
            plan.fichas.append(ruta_ficha(o, m))
            lo_suyo.append(ruta_ficha(o, m))
            habia = True
        if not habia:
            plan.sin_nada.append(m)

    # Lo que use otra máquina, o de lo que dependan copias que se conservan,
    # se conserva
    o.obj_dominios = list(plan.dominios)
    o.obj_ficheros = list(ficheros)
    cargar_dominios_vecinos(o)
    if ficheros:
        plan.ficheros, conservados = filtrar_borrables(o, ficheros)
        plan.conservados += conservados
    return plan


def mostrar_plan_eliminacion(o, plan):
    if plan.hay_algo():
        print("Se va a eliminar:")
        for d in plan.dominios:
            print("  máquina  %s (%s)" % (d, estado_dominio(d)))
        for f in plan.ficheros:
            print("  disco    %s" % f)
        for x in plan.dirs:
            print("  ficheros %s/" % x)
        for x in plan.fichas:
            print("  ficha    %s" % x)
    if plan.conservados:
        print("Se conserva:")
        for x in plan.conservados:
            print("  %s" % x)
    for x in plan.sin_nada:
        print("  (de '%s' no hay nada: ni la máquina %s-%s ni discos con ese nombre)"
              % (x, o.prefijo_dominio, x))


def ejecutar_eliminacion(o, plan):
    """Elimina lo del plan. Si una máquina no se puede eliminar, sigue con las
    demás y conserva lo suyo (sigue definida y lo usa) y las imágenes base de
    sus discos: lo deja en plan.fallidas, [(máquina, error)], y plan.conservar."""
    for d in plan.dominios:
        virsh("destroy", d)
        codigo, _, errores = virsh("undefine", d, *OPCIONES_UNDEFINE)
        if codigo != 0:
            # libvirt da primero «Failed to undefine…» y después el motivo
            lineas = [x.strip() for x in errores.splitlines() if x.strip()]
            plan.fallidas.append((d, re.sub(r"^error:\s*", "", lineas[-1]) if lineas
                                  else "«virsh undefine» ha terminado con el código %d" % codigo))
            print("  ✘ máquina %s: no se ha podido eliminar" % d)
            continue
        print("  ✔ máquina %s eliminada" % d)
    plan.conservar = lo_que_se_conserva(o, plan)
    for f in plan.ficheros:
        if os.path.realpath(f) not in plan.conservar:
            borrar_si_existe(f)
            print("  ✔ disco %s eliminado" % f)
    for x in plan.dirs:
        if os.path.realpath(x) not in plan.conservar:
            borrar_ruta(x)
            print("  ✔ ficheros %s eliminados" % x)
    for x in plan.fichas:
        if os.path.realpath(x) not in plan.conservar:
            borrar_si_existe(x)
            print("  ✔ ficha %s eliminada" % x)


def lo_que_se_conserva(o, plan):
    """Rutas reales de lo que se queda por las máquinas que no se han podido
    eliminar: lo suyo y, de sus discos, toda la cadena de imágenes base (al
    decidir qué se borraba se contaba con que desaparecían)."""
    conservar = {os.path.realpath(x) for d, _ in plan.fallidas for x in plan.de_maquina.get(d, [])}
    if not conservar:
        return conservar
    base_de = {os.path.realpath(c): os.path.realpath(b)
               for c, b in cargar_respaldos(o).items() if b}
    pendientes = list(conservar)
    while pendientes:
        base = base_de.get(pendientes.pop())
        if base and base not in conservar:
            conservar.add(base)
            pendientes.append(base)
    return conservar


def fallar_si_no_se_eliminaron(o, plan, repetir, sueltos=()):
    """Error 22 con las máquinas que no se han podido eliminar, lo que se
    conserva y cómo terminar (repetir: las opciones de la orden que lo termina)."""
    if not plan.fallidas:
        return
    varias = len(plan.fallidas) > 1
    propio = {os.path.realpath(x) for d, _ in plan.fallidas for x in plan.de_maquina.get(d, [])}
    msg = "No se han podido eliminar estas máquinas:" if varias else \
        "No se ha podido eliminar la máquina:"
    msg += "".join("\n  %s: %s" % (d, error) for d, error in plan.fallidas)
    msg += "\n%s, y se conserva lo suyo:" % ("Han quedado apagadas" if varias
                                            else "Ha quedado apagada")
    for etiqueta, rutas, final in (("disco   ", list(plan.ficheros) + list(sueltos), ""),
                                   ("ficheros", plan.dirs, "/"), ("ficha   ", plan.fichas, "")):
        for x in rutas:
            real = os.path.realpath(x)
            if real in plan.conservar and os.path.lexists(x):
                msg += "\n  %s %s%s%s" % (etiqueta, x, final, "" if real in propio else
                                          " (imagen base de un disco que se conserva)")
    sin_nombre = [f for d, _ in plan.fallidas for f in plan.sin_su_nombre.get(d, [])
                  if os.path.lexists(f)]
    msg += "\nRepita la orden, que vuelve a intentarlo con todo:"
    msg += "\n  %s %s%s" % (orden_provision(), prefijo_en_orden(o), repetir)
    msg += "\nSi vuelve a fallar, elimine %s a mano y repita después esa orden:" % (
        "las máquinas" if varias else "la máquina")
    msg += "".join("\n  %s" % orden_undefine(d) for d, _ in plan.fallidas)
    if sin_nombre:
        msg += "\nY los discos que no llevan su nombre, que esa orden ya no encontrará:"
        msg += "".join("\n  rm %s" % f for f in sin_nombre)
    fallar(22, msg)


def cancelar_eliminacion():
    print("Cancelado: no se ha eliminado nada.")
    raise FinProvision(0)


def eliminar_maquinas(o, nombres):
    """--eliminar NOMBRE...: muestra el plan, pide confirmación y elimina esas
    máquinas con sus discos, sus ficheros cloud-init y su ficha. Nunca un
    disco que use otra máquina. Si alguna no se elimina, falla con la orden
    para repetirlo solo con las que quedan."""
    plan = planificar_eliminacion(o, nombres)

    if not plan.hay_algo():
        msg = "No hay nada que eliminar."
        for x in plan.sin_nada:
            msg += "\n  '%s': no existe la máquina %s-%s ni discos con ese nombre." % (
                x, o.prefijo_dominio, x)
        for x in plan.conservados:
            msg += "\n  %s (se conserva)." % x
        msg += "\nPara ver lo que tiene: %s --listar" % orden_provision()
        fallar(22, msg)

    mostrar_plan_eliminacion(o, plan)
    if o.dry_run:
        print("  (--dry-run: no se elimina nada)")
        return
    if not confirmar(o, "¿Eliminar?"):
        cancelar_eliminacion()
    ejecutar_eliminacion(o, plan)
    # Se repite con lo que aún tiene algo: las máquinas que fallan y los
    # nombres cuyo disco se conserva (la imagen base de las que fallan)
    fallidas = {d for d, _ in plan.fallidas}
    quedan = [m for m in nombres if "%s-%s" % (o.prefijo_dominio, m) in fallidas
              or os.path.realpath(o.silo + "/" + disco_de(o, m)) in plan.conservar]
    fallar_si_no_se_eliminaron(o, plan, "--eliminar " + " ".join(quedan))


def eliminar_todo(o):
    """--eliminar-todo: todas las máquinas del alumno, los directorios
    cloud-init y las fichas que queden de otras, y, en una segunda pregunta,
    los discos del silo sin máquina (salvo las imágenes cloud)."""
    nombres = [d[len(o.prefijo_dominio) + 1:] for d in dominios_propios(o)]
    plan = planificar_eliminacion(o, nombres) if nombres else PlanEliminacion()

    # Directorios cloud-init que quedaran de máquinas que ya no existen
    patron = glob.escape("%s/cloudinit-%s" % (o.silo, o.prefijo_dominio)) + "-*"
    for d in sorted(glob.glob(patron)):
        if os.path.isdir(d) and d not in plan.dirs:
            plan.dirs.append(d)
    # Y sus fichas (las de las máquinas con su prefijo de dominio)
    for f in ficheros_del_silo(o, glob.escape(o.prefijo_fichero) + "*-ficha.txt"):
        primera = primera_linea_ficha(f)
        if primera and " %s-" % o.prefijo_dominio in primera and f not in plan.fichas:
            plan.fichas.append(f)

    # Discos del silo que quedarían sin máquina, salvo las imágenes cloud. Se
    # comprueba contra todos los dominios del servidor y contra todas las copias
    # del silo. Los discos de las máquinas ya están decididos (si el alumno dice
    # que no a estos, sus copias se quedan y no pueden perder su imagen base);
    # aquí solo se decide qué otros se pueden ofrecer.
    candidatos = []
    for f in ficheros_del_silo(o, "*.qcow2"):
        if imagen_protegida(o, f) or f in plan.ficheros:
            continue
        if o.prefijo_opt and not os.path.basename(f).startswith(o.prefijo_opt + "-"):
            continue
        candidatos.append(f)
    sueltos = []
    if candidatos:
        print("Comprobando qué discos del silo usa alguna máquina…")
        o.obj_dominios = list(plan.dominios)
        cargar_dominios_vecinos(o)
        borrables, conservados = filtrar_borrables(o, plan.ficheros + candidatos)
        sueltos = [f for f in borrables if f in candidatos]
        plan.conservados += conservados

    if not plan.hay_algo() and not sueltos:
        fallar(22, "No hay nada que eliminar: ni máquinas %s-* ni discos sin máquina en %s\n"
                   "(aparte de las imágenes cloud %s y %s, que se conservan siempre)."
               % (o.prefijo_dominio, o.silo, IMAGEN_NOBLE, IMAGEN_DEBIAN)
               + "".join("\n  %s (se conserva)." % x for x in plan.conservados))

    mostrar_plan_eliminacion(o, plan)
    if sueltos:
        print("Discos del silo sin máquina (se preguntará aparte):")
        for f in sueltos:
            print("  disco    %s" % f)
    if o.dry_run:
        print("  (--dry-run: no se elimina nada)")
        return

    if plan.hay_algo():
        if not confirmar(o, "¿Eliminar las máquinas con sus discos?"):
            cancelar_eliminacion()
        ejecutar_eliminacion(o, plan)
    if sueltos:
        if confirmar(o, "¿Eliminar también los %d discos sin máquina?" % len(sueltos)):
            for f in sueltos:
                # La imagen base de un disco que se conserva, también se conserva
                if os.path.realpath(f) not in plan.conservar:
                    borrar_si_existe(f)
                    print("  ✔ disco %s eliminado" % f)
        else:
            print("Los discos sin máquina se conservan.")
    fallar_si_no_se_eliminaron(o, plan, "--eliminar-todo", sueltos)
