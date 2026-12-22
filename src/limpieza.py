# --- provision: conflictos con lo que ya existe, y --limpiar -----------------------
#
# El script siempre crea dominios y discos nuevos. Si alguno de los que va a
# crear ya existe, se detiene y lo dice; con --limpiar los elimina antes, pero
# solo exactamente esos: nunca otro dominio ni otro fichero del silo.
#
# Aquí están también las comprobaciones que comparten --limpiar, --eliminar y
# --eliminar-todo para no borrar nunca lo que no se debe:
#   - un disco que use cualquier máquina del servidor que no se vaya a eliminar;
#   - una imagen de la que dependa (directa o indirectamente) una copia que se
#     conserva;
#   - las imágenes cloud de partida;
#   - un dominio cuyos discos no están en el silo (no lo ha creado el alumno
#     con este script, aunque su nombre lo parezca: p.ej. con --prefijo).
# Si alguna no se puede hacer (virsh o qemu-img fallan), no se elimina nada.


def cargar_dominios_vecinos(o, objetivo=None):
    """Dominios «vecinos»: TODOS los del servidor que no son objetivo de esta
    ejecución (o.obj_dominios, si no se dice otro). Cualquiera de ellos podría
    estar usando un fichero de este silo. Deja en o.disco_usado_por, para cada
    fichero, el primer vecino que lo usa."""
    if objetivo is None:
        objetivo = o.obj_dominios
    o.disco_usado_por = {}
    for d in dominios_del_servidor():
        if d in objetivo:
            continue
        for f in discos_persistentes(d):
            o.disco_usado_por.setdefault(f, d)


def dominio_en_silo(o, dominio):
    """¿Es el dominio de este silo? Todos sus discos tienen que estar en el silo
    (salvo el CD-ROM de cloud-init que deja virt-install), y al menos uno."""
    n = 0
    for f in discos_persistentes(dominio, admitir_guion=True):
        if f.startswith(o.silo + "/"):
            n += 1
        elif not f.endswith("cloudinit.iso"):
            return False
    return n > 0


def ficheros_del_silo(o, *patrones):
    """Los ficheros del silo que casan con cada patrón, en el orden de bash
    (cada patrón ordenado por separado)."""
    ficheros = []
    for patron in patrones:
        ficheros += sorted(glob.glob(os.path.join(glob.escape(o.silo), patron)))
    return [f for f in ficheros if os.path.isfile(f)]


def cargar_respaldos(o):
    """Imagen base de cada qcow2 (y .img) del silo, leída una sola vez: un
    qemu-img por fichero, y todo lo demás se calcula sobre ese mapa."""
    if o.respaldos is None:
        o.respaldos = {}
        for f in ficheros_del_silo(o, "*.qcow2", "*.img"):
            o.respaldos[f] = leer_respaldo(f)
    return o.respaldos


def copias_directas(o, ruta):
    """Copias del silo cuya imagen base es este fichero."""
    return sorted(c for c, b in cargar_respaldos(o).items() if b == ruta)


def filtrar_borrables(o, ficheros, codigo=22):
    """Decide cuáles de estos ficheros se pueden eliminar. Se conservan:
      - las imágenes cloud de partida;
      - los que use una máquina que no se va a eliminar;
      - aquellos de los que dependa una copia que se conserva, aunque sea a
        través de otra (si una copia se queda, se queda toda su cadena).
    Si de algún fichero que se conserva no se puede leer su imagen base (podría
    ser cualquiera de ellos), termina con el error «codigo» sin decidir nada.
    Devuelve (borrables, conservados), con «nombre: motivo» en conservados.
    Antes hay que llamar a cargar_dominios_vecinos.

    El orden de los motivos de «imagen base de» puede no ser el de bash, que
    recorre sus tablas en el orden de su hash; aquí se recorren ordenadas."""
    respaldos = cargar_respaldos(o)
    candidatos, conservados = [], []
    for f in ficheros:
        if imagen_protegida(o, f):
            conservados.append("%s: es una imagen cloud de partida (nunca se borra)"
                               % os.path.basename(f))
        elif f in o.disco_usado_por:
            conservados.append("%s: lo usa la máquina '%s'"
                               % (os.path.basename(f), o.disco_usado_por[f]))
        else:
            candidatos.append(f)
    # Lo que se conserva por depender de ello una copia que se queda. Se repite
    # hasta que no cambia nada, para recorrer cadenas de cualquier longitud.
    cambio = True
    while cambio:
        cambio = False
        for f in sorted(candidatos):
            for c in sorted(respaldos):
                if respaldos[c] == f and c not in candidatos:
                    candidatos.remove(f)
                    conservados.append("%s: es la imagen base de %s, que se conserva"
                                       % (os.path.basename(f), os.path.basename(c)))
                    cambio = True
                    break
    ilegibles = sorted(c for c in respaldos if respaldos[c] is None and c not in candidatos)
    if ilegibles and candidatos:
        fallar(codigo, "No se puede leer de qué imagen es copia%s (falla «qemu-img info»):\n%s"
                       "Cualquiera de los discos que se iban a eliminar podría ser su imagen "
                       "base, así que no se sigue adelante.\nSi es un disco suyo, compruebe que "
                       "puede leerlo (y, si no lo necesita, elimínelo con rm).\nSi no sabe "
                       "de dónde ha salido o no es suyo, avise a su profesor."
               % ("" if len(ilegibles) == 1 else " cada uno de estos ficheros",
                  "".join("  ls -l %s\n" % c for c in ilegibles)))
    return [f for f in ficheros if f in candidatos], conservados


def remedio_examen(o):
    """Con --examen-glusterfs los nombres son fijos. Suele pasar con los nodos del
    boletín hechos a mano: si sus discos se llaman de otra forma, --limpiar no los
    elimina y siguen dependiendo de gluster-base.qcow2. --eliminar sí, porque
    borra los discos conectados."""
    orden = "%s %s" % (orden_provision(), prefijo_en_orden(o))
    return ("Mire qué máquinas tiene y elimine antes, con sus discos, las que usan esos "
            "ficheros o sus copias:\n"
            "  %s--listar\n"
            "  %s--eliminar MAQUINA [MAQUINA...]\n"
            "y después repita la orden. Si las creó con otro --prefijo (o sin él), cámbielo en "
            "esas dos órdenes.\nSi no sabe de qué máquina es algún disco, no lo borre: avise a "
            "su profesor." % (orden, orden))


def disco_provisional(disco):
    """Donde se construye una imagen base GlusterFS hasta que está lista
    (gluster-base.qcow2 → gluster-base.nueva.qcow2): mientras, la anterior y lo
    que sale de ella siguen como estaban."""
    raiz, extension = os.path.splitext(disco)
    return raiz + ".nueva" + extension


def base_que_se_construye(o):
    """(dominio, disco) de la imagen base GlusterFS que va a construir esta
    orden, o None si no construye ninguna."""
    if o.cluster and not o.base_opt:
        return "%s-%s" % (o.prefijo_dominio, CLUSTER_BASE), disco_base_cluster(o)
    if o.glusterfs:
        return o.vm_name, o.disco_main
    return None


def marca_de_base(o, dominio):
    """Fichero con el UUID de la máquina en la que se construye una imagen base
    GlusterFS (crear_base_gluster), junto a sus ficheros cloud-init."""
    return "%s/cloudinit-%s/base-en-construccion" % (o.silo, dominio)


def es_base_a_medias(o, dominio):
    """¿Es esta máquina una imagen base GlusterFS que no llegó a estar lista? Al
    terminar bien, la máquina se elimina: si sigue definida la misma (el mismo
    UUID), la construcción falló o se cortó. Una máquina normal con ese nombre, o
    una base hecha a mano, no lo son."""
    uuid = (leer_bytes(marca_de_base(o, dominio)) or b"").decode("ascii", "replace").strip()
    return bool(uuid) and virsh_salida("domuuid", dominio).strip() == uuid


def lo_que_estorba(o, base, dominios, ficheros):
    """(dominios, discos) que hay que eliminar antes de construir la imagen base
    nueva; el resto espera a que esté lista. Son la máquina con el nombre de la
    base y el disco provisional. También el disco con el nombre definitivo, si es
    el de una base a medias y nada más depende de él: sin su máquina, parecería una
    imagen base buena.

    Lo que espera se conserva si la base nueva no llega a estar lista, así que
    aquí cuenta como lo que se conserva: si depende del disco provisional (o no se
    puede saber de qué depende), error 21."""
    vm, disco = base
    ahora_d = [d for d in dominios if d == vm]
    ahora_f = [f for f in ficheros if f == disco_provisional(disco)]
    a_medias = [f for f in ficheros if f == disco and ahora_d and es_base_a_medias(o, vm)
                and f in discos_persistentes(vm)]
    if not ahora_f and not a_medias:
        return ahora_d, []      # sin recorrer las máquinas de todo el servidor
    cargar_dominios_vecinos(o, ahora_d)
    _, conservados = filtrar_borrables(o, ahora_f, codigo=21)
    if conservados:
        fallar(21, "Antes de construir la imagen base nueva hay que eliminar este disco, y no "
                   "se puede:\n" + "".join("  %s\n" % x for x in conservados)
               + remedio_examen(o))
    return ahora_d, ahora_f + filtrar_borrables(o, a_medias, codigo=21)[0]


def comprobar_aplazado(o):
    """Con la imagen base nueva lista, y antes de eliminar lo que esperaba a que
    lo estuviera (o.eliminar_con_la_base): la construcción dura minutos, y en ese
    tiempo otra máquina puede haber empezado a usar un disco, o haberse hecho una
    copia. Lo que ya no existe sale de la lista. Si algo ya no se puede eliminar,
    error 21 sin eliminar nada."""
    dominios, ficheros = o.eliminar_con_la_base
    if not dominios and not ficheros:
        return
    existentes = dominios_del_servidor()
    dominios[:] = [d for d in dominios if d in existentes]
    ficheros[:] = [f for f in ficheros if os.path.lexists(f)]
    cargar_dominios_vecinos(o, dominios)
    o.respaldos = None      # se vuelve a leer: puede haber copias nuevas
    problemas = ["%s: sus discos ya no están en su silo" % d for d in dominios
                 if not dominio_en_silo(o, d)]
    problemas += filtrar_borrables(o, ficheros, codigo=21)[1]
    if problemas:
        fallar(21, "La imagen base nueva está lista, pero mientras se construía ha cambiado "
                   "algo de lo que había antes\ny ya no se puede eliminar:\n"
               + "".join("  %s\n" % x for x in problemas)
               + "Por eso no se elimina nada de ello%s.\n"
               % (" ni se crean los nodos" if o.cluster else "")
               + remedio_examen(o))


def nodos_con_instantanea(o, dominios):
    """--examen-glusterfs: True si existen los cuatro nodos y todos tienen la
    instantánea estado_inicial (se pueden dejar como nuevos sin construirlos)."""
    nodos = ["%s-%s" % (o.prefijo_dominio, host) for host in CLUSTER_NODOS]
    return all(n in dominios and virsh_ok("snapshot-info", n, "--snapshotname",
                                          INSTANTANEA_INICIAL) for n in nodos)


def eliminar_elementos(o, dominios, ficheros):
    """Elimina lo que ya ha aceptado eliminar comprobar_conflictos (--limpiar).
    Anota cada elemento en cuanto está eliminado (o.eliminados_antes) y lo
    quita de lo pendiente (o.eliminar_con_la_base): la marcha atrás dice qué
    se ha eliminado y qué sigue como estaba."""
    pendientes_d, pendientes_f = o.eliminar_con_la_base
    for d in list(dominios):
        virsh("destroy", d)
        if not virsh_ok("undefine", d, *OPCIONES_UNDEFINE):
            fallar(21, "No se ha podido eliminar el dominio '%s'. Inténtelo a mano:\n"
                       "  virsh destroy %s; %s" % (d, d, orden_undefine(d)))
        o.eliminados_antes.append("dominio %s" % d)
        if d in pendientes_d:
            pendientes_d.remove(d)
            o.aplazado_eliminado = True
        print("  ✔ dominio %s eliminado" % d)
    for f in list(ficheros):
        borrar_si_existe(f)
        o.eliminados_antes.append("disco %s" % f)
        if f in pendientes_f:
            pendientes_f.remove(f)
            o.aplazado_eliminado = True
        print("  ✔ disco %s eliminado" % f)
    if o.sueltos_borrables and not pendientes_d:
        print("  Los discos que quedan sueltos, si no los necesita, puede borrarlos con:")
        print("  rm %s" % " ".join(o.sueltos_borrables))
        o.sueltos_borrables = []


def avisar_discos_sueltos(o, dominios, ficheros):
    """--limpiar: los discos del silo conectados a las máquinas que se van a
    eliminar y que no se eliminan con ellas (la anterior tenía más que la que se
    va a crear). Aquí solo se dicen: la orden para borrarlos la da
    eliminar_elementos, cuando las máquinas que los usan ya no existen."""
    sueltos = []
    try:
        for d in dominios:
            for f in discos_persistentes(d):
                # La imagen de partida (--base) la va a necesitar la máquina nueva; una
                # ISO es el medio de un CD-ROM, no un disco de la máquina
                if (f.startswith(o.silo + "/") and f not in o.obj_ficheros and f != o.base_img
                        and not f.endswith(".iso") and f not in sueltos and os.path.isfile(f)):
                    sueltos.append(f)
        if sueltos:
            cargar_dominios_vecinos(o)
    except ErrorProvision:
        return      # es solo un aviso: no para la orden
    # Los que usa otra máquina no quedan sueltos
    sueltos = [f for f in sueltos if f not in o.disco_usado_por]
    if not sueltos:
        return
    print("Estos discos de %s no se eliminan y quedarán sueltos en su silo:"
          % ("esa máquina" if len(dominios) == 1 else "esas máquinas"))
    for f in sueltos:
        print("  %s" % os.path.basename(f))
    try:
        borrables, _ = filtrar_borrables(o, ficheros + sueltos, codigo=21)
    except ErrorProvision:
        return      # sin poder comprobar de qué dependen otras copias, sin la orden
    o.sueltos_borrables = [f for f in borrables if f in sueltos]


def comprobar_conflictos(o, solo_detectar=False):
    """¿Choca lo que se va a crear (o.obj_dominios, o.obj_ficheros) con lo que
    ya existe? Sin --limpiar, error 21 con las opciones; con --limpiar, lo
    enumera y (salvo en --dry-run) lo elimina, previa confirmación. Si la orden
    construye una imagen base GlusterFS, lo que no estorba para construirla se
    elimina cuando está lista (crear_base_gluster): si falla, se conserva. Con
    solo_detectar (la pasada previa a la descarga), --limpiar solo avisa."""
    dominios, ficheros = [], []
    for d in o.obj_dominios:
        if virsh_ok("dominfo", d):
            # Un dominio que se llama como los que crea el script pero tiene
            # sus discos fuera del silo es de otra persona (o hecho a mano):
            # ni se elimina ni se aconseja eliminarlo
            if not dominio_en_silo(o, d):
                fallar(21, "Ya existe una máquina llamada '%s', pero sus discos no están en su "
                           "silo:\nno la ha creado este script para usted (puede ser de otro usuario "
                           "del servidor), así que no se toca.\n%s"
                       % (d, "Si la hizo usted a mano y no la necesita, elimínela (virsh "
                             "destroy y virsh undefine) y repita\nla orden. Si no es suya o no "
                             "está seguro, avise a su profesor." if o.examen else
                          "Elija otro nombre de máquina, u otro --prefijo."))
            dominios.append(d)
    ficheros = [f for f in o.obj_ficheros if os.path.exists(f)]
    if not dominios and not ficheros:
        return

    base = base_que_se_construye(o)
    # Un fichero que ya existe puede ser el disco de otra máquina (hecha a mano
    # con otro nombre, o de otro prefijo) o el respaldo de otras copias.
    # Entonces ni se elimina ni se aconseja eliminarlo.
    if ficheros:
        cargar_dominios_vecinos(o)
        _, conservados = filtrar_borrables(o, ficheros, codigo=21)
        if conservados:
            # El nombre del disco provisional no se elige: cambiar el de la máquina
            # no siempre lo evita, y en el clúster no se puede
            provisional = base and os.path.basename(disco_provisional(base[1])) + ":"
            fallar(21, "Algunos de los discos que este script tendría que crear ya existen y no "
                       "se pueden eliminar:\n" + "".join("  %s\n" % x for x in conservados)
                   + (remedio_examen(o) if o.examen or (
                      base and any(x.startswith(provisional) for x in conservados)) else
                      "Elija otro nombre de máquina (o de disco, con --disco), u otro --prefijo."))

    # Si la orden construye una imagen base GlusterFS, al empezar solo se elimina
    # lo que estorba para construirla
    ahora_d, ahora_f = dominios, ficheros
    if base and o.limpiar:
        ahora_d, ahora_f = lo_que_estorba(o, base, dominios, ficheros)

    # En la pasada previa a la descarga solo se avisa; con --limpiar, la
    # eliminación se hace en la pasada definitiva
    if solo_detectar and o.limpiar:
        return

    if not o.limpiar:
        msg = "Ya existen elementos que este script tendría que crear:"
        msg += "".join("\n  dominio  %s" % d for d in dominios)
        msg += "".join("\n  disco    %s" % f for f in ficheros)
        msg += "\n\nEl script siempre crea máquinas y discos nuevos. Tiene estas opciones:"
        msg += "\n  a) Eliminarlos usted:"
        msg += "".join("\n       virsh destroy %s; %s" % (d, orden_undefine(d)) for d in dominios)
        if dominios:
            msg += ("\n       (si la máquina ya está apagada, 'virsh destroy' dará un error; "
                    "es normal)")
        msg += "".join("\n       rm %s" % f for f in ficheros)
        msg += ("\n  b) Repetir el comando añadiendo --limpiar, que elimina exactamente eso y "
                "nada más.")
        # El disco de una máquina no sirve de imagen base (error 39)
        if (o.cluster and base and base[1] in ficheros
                and (base[0] not in dominios or base[1] not in discos_persistentes(base[0]))):
            msg += "\n  c) Reutilizar la imagen base que ya tiene, sin volver a construirla:"
            msg += "\n       %s %s--gluster-cluster --base %s" % (
                orden_provision(), prefijo_en_orden(o), os.path.basename(disco_base_cluster(o)))
            msg += "\n     (añada --limpiar si además existen los nodos)"
        fallar(21, msg)

    luego_d = [d for d in dominios if d not in ahora_d]
    luego_f = [f for f in ficheros if f not in ahora_f]

    print("%s: se van a eliminar estos elementos (y solo estos):"
          % (OPCION_EXAMEN if o.examen else "--limpiar"))
    for d in dominios:
        print("  dominio  %s" % d)
    for f in ficheros:
        print("  disco    %s" % f)
    if luego_d or luego_f:
        print("  (se eliminan cuando la base nueva esté lista: si no llega a estarlo, se "
              "conservan)")
        if ahora_d or ahora_f:
            print("  (menos estos, que se eliminan al empezar: %s)"
                  % ", ".join(ahora_d + [os.path.basename(f) for f in ahora_f]))
    avisar_discos_sueltos(o, dominios, ficheros)
    if o.examen and nodos_con_instantanea(o, dominios):
        print("Sus cuatro nodos tienen la instantánea %s. Para dejarlos como recién creados"
              % INSTANTANEA_INICIAL)
        print("no hace falta construirlos de nuevo: basta revertir la instantánea %s"
              % INSTANTANEA_INICIAL)
        print("(unos segundos; se pierde lo que haya hecho en ellos) y arrancarlos:")
        print("  for n in %s; do virsh snapshot-revert %s-$n %s; done"
              % (" ".join(CLUSTER_NODOS), o.prefijo_dominio, INSTANTANEA_INICIAL))
        print("  for n in %s; do virsh start %s-$n; done"
              % (" ".join(CLUSTER_NODOS), o.prefijo_dominio))
        print("Si sigue, se eliminan y se construyen desde cero.")
    if o.examen and dominios:
        print("OJO: se pierde todo lo que haya hecho en esas máquinas (p.ej., el boletín 2).")
    if o.dry_run:
        print("  (--dry-run: no se elimina nada)")
        print()
        return

    if not confirmar(o, "¿Eliminar estos elementos?"):
        print("Cancelado: no se ha eliminado nada.")
        if o.examen:
            print("No se ha creado nada: sus máquinas siguen como estaban.")
        else:
            print("No se ha creado nada. Use otro nombre de máquina (o --prefijo) para no pisar "
                  "lo que ya tiene.")
        raise FinProvision(0)

    o.eliminar_con_la_base = (luego_d, luego_f)
    eliminar_elementos(o, ahora_d, ahora_f)
    print()


RESPUESTAS_SI = ("s", "S", "si", "sí", "Si", "Sí", "SI", "SÍ")


def confirmar(o, pregunta):
    """Pregunta sí/no por teclado. Con --si se da por contestada que sí. Sin
    terminal y sin --si no se puede preguntar, y eliminar sin confirmación sería
    peligroso (p.ej. desde un ssh sin sesión): se detiene con el error 23."""
    if o.si:
        print("%s [s/N] s   (--si)" % pregunta)
        return True
    if not sys.stdin.isatty():
        fallar(23, "Hace falta confirmar («%s») y no hay terminal para preguntarle.\n"
                   "No se ha eliminado nada. Si de verdad quiere hacerlo sin preguntas (p.ej. "
                   "desde\notro script), repita el comando añadiendo --si." % pregunta)
    # Como «read -r -p»: la pregunta por stderr; sin respuesta (fin de la
    # entrada), un salto de línea por stdout
    sys.stderr.write("%s [s/N] " % pregunta)
    sys.stderr.flush()
    linea = sys.stdin.readline()
    if not linea.endswith("\n"):
        respuesta = ""
        print()
    else:
        respuesta = linea[:-1].strip(" \t")
    return respuesta in RESPUESTAS_SI


def prefijo_en_orden(o):
    """«--prefijo PREFIJO » en las órdenes que se sugieren, si se usó."""
    return "--prefijo %s " % o.prefijo_opt if o.prefijo_opt else ""
