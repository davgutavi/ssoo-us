# --- provision: una máquina suelta ---------------------------------------------------


def construir_comando(o, nombre, ram, vcpus, discos):
    """La orden de virt-install, como lista para poder ejecutarla y mostrarla
    tal cual. Usa los ficheros cloud-init generados justo antes. Los discos se
    conectan en el orden dado: el primero es vda (detect_zeroes y discard: DESARROLLO.md)."""
    orden = ["virt-install", "--quiet", "--name", nombre, "--ram", str(ram),
             "--vcpus", str(vcpus), "--import"]
    for disco in discos:
        orden += ["--disk", "path=%s,format=qcow2,bus=virtio,discard=unmap,detect_zeroes=unmap" % disco]
    cloud_init = "user-data=%s,meta-data=%s" % (o.user_data, o.meta_data)
    if o.network_data:
        cloud_init += ",network-config=%s" % o.network_data
    orden += ["--os-variant", o.os_variant, "--network", "network=%s" % o.red.nombre,
              "--cloud-init", cloud_init,
              "--graphics", "none" if o.no_graficos else "spice", "--noautoconsole"]
    o.virt_install_cmd = orden


def texto_comando(o):
    """La orden de virt-install, legible: una opción por línea."""
    orden = o.virt_install_cmd
    lineas, i = ["  virt-install \\"], 1
    while i < len(orden):
        arg = orden[i]
        siguiente = orden[i + 1] if i + 1 < len(orden) else ""
        if arg.startswith("--") and siguiente and not siguiente.startswith("--"):
            linea, i = "    %s %s" % (arg, siguiente), i + 2
        else:
            linea, i = "    %s" % arg, i + 1
        lineas.append(linea + (" \\" if i < len(orden) else ""))
    return lineas


def calcular_objetivos(o):
    """Qué va a crear esta ejecución (dominios y ficheros). Se calcula antes de la
    validación que cuesta tiempo (la descarga de la imagen), para avisar de un
    conflicto cuanto antes."""
    if o.cluster:
        objetivos_cluster(o)
        return
    o.extras = discos_extra(o, o.maquina, UNIDADES_EXTRA) if o.extra_disks else []
    if o.disco_main in o.extras:
        fallar(16, "El nombre de disco '%s' coincide con uno de los discos extra que se "
                   "crearían.\nElija otro nombre para el disco principal."
               % os.path.basename(o.disco_main))
    o.obj_dominios = [o.vm_name]
    o.obj_ficheros = [o.disco_main] + o.extras
    if o.glusterfs:
        o.obj_ficheros.append(disco_provisional(o.disco_main))


def avisar_imagen_falta(o):
    """En --dry-run, si la imagen de partida no está en el silo."""
    if not o.base_img_falta:
        return
    compartida = imagen_compartida(o)
    if compartida:
        print("    Imagen  : %s no está en el silo; se copiará de %s"
              % (os.path.basename(o.base_img), compartida))
    else:
        print("    Imagen  : %s no está en el silo; se descargará de"
              % os.path.basename(o.base_img))
        print("              %s" % o.base_img_url)


def mostrar_plan_maquina(o):
    """Plan de --dry-run de una máquina suelta: genera los ficheros (en el
    directorio .dry-run) y enseña lo que se haría."""
    generar_cloudinit(o, o.vm_name, o.host_name, o.ip, "gluster" if o.glusterfs else "normal")
    construir_comando(o, o.vm_name, o.ram_mb, o.vcpus, [o.disco_main] + o.extras)

    print("→ MODO SIMULACIÓN (--dry-run): no se creará ninguna máquina.")
    print()
    print("✔ Validaciones superadas.")
    print("    Usuario : %s" % o.usuario)
    if o.prefijo_opt:
        print("    Prefijo : %s (sustituye al usuario en los dominios y en los discos)"
              % o.prefijo_opt)
    print("    Máquina : %s  (hostname: %s)" % (o.vm_name, o.host_name))
    print("    Sistema : %s; variante %s" % (descripcion_imagen(o.imagen), o.os_variant))
    print("    Red     : %s (pasarela %s, prefijo /%d)" % (o.red.nombre, o.red.pasarela,
                                                         o.red.prefijo))
    if o.ip:
        print("    IP      : %s, disponible para asignación fija" % o.ip)
    else:
        print("    IP      : por DHCP")
    print("    Recursos: %d MB y %d vCPU" % (o.ram_mb, o.vcpus))
    avisar_imagen_falta(o)
    print()
    print("✔ Ficheros cloud-init generados en %s/" % o.workdir)
    print()
    print("Discos que se crearían en %s:" % o.silo)
    print("    %s  (%s, %s)" % (os.path.basename(o.disco_main),
                                origen_disco_principal(o, o.base_img), o.tam_disco))
    for disco in o.extras:
        print("    %s  (%s)" % (os.path.basename(disco), TAM_DISCO_EXTRA))
    print()
    print("Comando que se ejecutaría:")
    print()
    for linea in texto_comando(o):
        print(linea)
    print()
    if o.glusterfs:
        print("Al terminar cloud-init, la máquina se apagaría y se eliminaría el dominio,")
        print("dejando solo %s como imagen base." % os.path.basename(o.disco_main))
    else:
        print("Al terminar cloud-init, se expulsaría su medio y la máquina se apagaría y se")
        print("volvería a arrancar, para que se ejecute con su configuración definitiva.")
        if not o.no_ficha:
            print("El resumen final se guardaría en %s (sin ella: --no-ficha)."
                  % ruta_ficha(o, o.maquina))
    print()
    print("No se ha creado ni modificado ninguna máquina, disco ni red.")


# virt-install sube la ISO de cloud-init al silo del sistema boot-scratch, común
# a todos los usuarios del servidor. Si otro virt-install trabaja en él en ese
# momento, libvirt rechaza la operación con este mensaje, antes de definir la
# máquina; basta con volver a intentarlo. En un examen, toda la clase lanza la
# orden a la vez. El mensaje lo escribe libvirtd en su idioma, no en el del
# cliente (LC_ALL=C no le afecta); en los servidores de la asignatura llega en
# inglés aunque alguno tenga LANG=es_ES, porque libvirt no tiene instalada su
# traducción (DESARROLLO.md, «Varias creaciones a la vez»).
CHOQUE_BOOT_SCRATCH = "asynchronous jobs running"
INTENTOS_VIRT_INSTALL = 5


def espera_reintento(semilla, intento, maximo=10):
    """Segundos antes del siguiente intento, de 2 a «maximo» (10): al azar, para
    que dos órdenes que han chocado no vuelvan a coincidir. Con un generador
    propio y una semilla explícita (el PID y el intento), no con el global. Los
    tests acortan «maximo» con CI_PROVISION_REINTENTO_SECS (0: sin espera)."""
    return random.Random("%d-%d" % (semilla, intento)).uniform(min(2, maximo), maximo)


def lanzar_virt_install(o, nombre):
    """virt-install, reintentándolo si choca con otra creación en boot-scratch
    y la máquina no ha llegado a definirse. Cualquier otro fallo, como siempre:
    sus errores en pantalla y FalloInesperado."""
    for intento in range(1, INTENTOS_VIRT_INSTALL + 1):
        codigo, errores = ejecutar_recogiendo_errores(o.virt_install_cmd)
        if not (codigo != 0 and CHOQUE_BOOT_SCRATCH in errores
                and not virsh_ok("dominfo", nombre)):
            sys.stderr.write(errores)
            sys.stderr.flush()
            if codigo != 0:
                raise FalloInesperado(codigo)
            return
        registrar("virt-install de %s: libvirt ocupado con otra creación (intento %d de %d)"
                  % (nombre, intento, INTENTOS_VIRT_INSTALL))
        if intento == INTENTOS_VIRT_INSTALL:
            fallar(38, "libvirt no ha aceptado la creación de '%s' en %d intentos: estaba "
                       "ocupado creando a la vez\nmáquinas de otros usuarios del servidor. "
                       "Es pasajero: repita la orden." % (nombre, INTENTOS_VIRT_INSTALL))
        espera = espera_reintento(os.getpid(), intento, o.esperas["REINTENTO_SECS"])
        print("→ Otro usuario del servidor está creando una máquina en este momento; se vuelve "
              "a intentar en %d s (intento %d de %d)…"
              % (round(espera), intento + 1, INTENTOS_VIRT_INSTALL))
        time.sleep(espera)


def crear_dominio(o, nombre):
    """Ejecuta virt-install y registra el dominio para poder deshacerlo. Se
    registra ANTES de lanzarlo: si virt-install define el dominio y luego falla
    (o llega un Ctrl+C), el rollback tiene que eliminarlo. Pero solo si no
    existe ya: lo habría creado otra orden (ci-provision, que no toma el
    bloqueo del silo) y la marcha atrás no debe tocarlo."""
    if virsh_ok("dominfo", nombre):
        fallar(21, "La máquina '%s' ya existe: la ha creado otra orden mientras se ejecutaba "
                   "esta.\nNo se ha tocado. Compruébelo con: virsh list --all" % nombre)
    o.dominios_creados.append(nombre)
    lanzar_virt_install(o, nombre)
    registrar("creada la máquina %s" % nombre)
    # Para reconocerlo después: otra orden con --limpiar puede eliminarlo y
    # crear otro con el mismo nombre mientras esta espera (ver sustituida)
    o.uuids[nombre] = virsh_salida("domuuid", nombre).strip()


def crear_maquina(o, vm, host, ip, modo, disco, base, extras=()):
    """Una máquina: cloud-init, discos y dominio, registrándolo todo para el
    rollback. Lo usan la máquina suelta, la base GlusterFS y cada nodo."""
    generar_cloudinit(o, vm, host, ip, modo)
    construir_comando(o, vm, o.ram_mb, o.vcpus, [disco] + list(extras))
    # Si al deshacer no se puede eliminar el dominio, esto es lo que se conserva
    o.ficheros_de[vm] = [disco] + list(extras) + [o.workdir]

    print("→ Creando el disco %s (%s, %s)…" % (os.path.basename(disco),
                                             origen_disco_principal(o, base), o.tam_disco))
    crear_disco_principal(o, disco, base, o.tam_disco)
    if extras:
        print("→ Creando %d discos extra de %s (%s … %s)…" % (
            len(extras), TAM_DISCO_EXTRA, os.path.basename(extras[0]),
            os.path.basename(extras[-1])))
        for d in extras:
            crear_disco_vacio(o, d, TAM_DISCO_EXTRA)

    print("→ Creando la máquina '%s' con cloud-init…" % vm)
    crear_dominio(o, vm)
    if ip:
        o.ip_esperada[vm] = ip


def ejecutar_maquina(o):
    """Una máquina suelta (o, con --glusterfs, solo la imagen base): la crea,
    espera a que cloud-init termine (salvo con --no-wait), expulsa su medio, la
    reinicia en frío y da el resumen. Con --dry-run solo muestra el plan."""
    # Conflictos con lo que ya exista (y --limpiar, si se pidió)
    comprobar_conflictos(o)
    if o.dry_run:
        mostrar_plan_maquina(o)
        return

    # Base GlusterFS: se construye, se apaga y se elimina el dominio
    if o.glusterfs:
        crear_base_gluster(o, o.vm_name, o.host_name, o.disco_main)
        creacion_completada(o)
        print_summary_base(o)
        return

    crear_maquina(o, o.vm_name, o.host_name, o.ip, "normal", o.disco_main, o.base_img, o.extras)
    creacion_completada(o)
    print("✔ Máquina creada y arrancada.")
    print("-------------------------------------------")

    if o.no_wait:
        print("Omitiendo la espera (--no-wait activo).")
        print("NOTA: la máquina sigue configurándose por dentro. No se expulsa el medio de")
        print("      cloud-init ni se reinicia en frío.")
        aviso_on_reboot([o.vm_name])
    # Solo se expulsa el medio de cloud-init, y se reinicia, si consta que la
    # máquina ya terminó de configurarse: antes interrumpiría a cloud-init
    elif esperar_configuradas(o, [o.vm_name]):
        if not sustituida(o, o.vm_name):
            eject_cloudinit_media(o, o.vm_name)
            reiniciar_en_frio(o, [o.vm_name])
    else:
        aviso_sin_terminar(o, [o.vm_name])

    if o.paradas.get(o.vm_name) == "eliminada":
        return      # ni resumen ni ficha de una máquina que no existe
    con_ficha(o, [(ruta_ficha(o, o.maquina), "de la máquina %s" % o.vm_name)], print_summary)
    avisar_known_hosts(o, [o.ip or o.ips_detectadas.get(o.vm_name, "")])


def servidor_fqdn():
    nombre = socket.gethostname() or "SERVIDOR"
    return nombre if "." in nombre else nombre + ".lsi.us.es"


def bloque_acceso(o, vm, ip):
    """Líneas de «Acceso» del resumen, iguales para una máquina suelta y para el
    clúster."""
    print("  %-42s %s" % ("ssh administrador@%s" % ip, "con su clave pública"))
    if o.ssh_pass:
        print("  %-42s %s" % ("", "(o con la contraseña: %s)" % o.ssh_pass))
    elif o.imagen == "ubuntu-base":
        print("  %-42s %s" % ("", "(o con la contraseña de ubuntu-base del boletín 1; sudo la pide)"))
    consola = "virsh console %s" % vm
    if o.no_root and not o.ssh_pass and o.imagen == "ubuntu-base":
        print("  %-42s %s" % (consola, "administrador, con la contraseña de ubuntu-base"))
    elif o.no_root and not o.ssh_pass:
        print("  %-42s %s" % (consola, "(con --no-root y sin --ssh-pass nadie entra por consola: "
                                       "use SSH)"))
    elif o.no_root:
        print("  %-42s %s" % (consola, "administrador, contraseña: %s" % o.ssh_pass))
    else:
        print("  %-42s %s" % (consola, "root, contraseña: %s" % PASS_CONSOLA))
    if not o.no_graficos:
        print("  virt-viewer --connect qemu+ssh://%s@%s/system %s" % (o.usuario, servidor_fqdn(), vm))
    if o.imagen == "ubuntu-base" and not o.ssh_pass:
        print()
        print("AVISO: 'administrador' conserva la contraseña de ubuntu-base, que es la misma para "
              "toda")
        print("       la clase, y entra por SSH con ella (y con sudo). Cualquier usuario del "
              "servidor")
        print("       podría entrar en esta máquina. Cámbiela dentro con: passwd")


def print_summary(o):
    """Resumen final de una máquina suelta."""
    vm_ip = o.ips_detectadas.get(o.vm_name) or o.ip_vista.get(o.vm_name, "")
    if o.ip and vm_ip and vm_ip != o.ip:
        ip_mostrar = ("%s (fija)  AVISO: la máquina ha respondido en %s; la configuración de red "
                      "no se ha aplicado" % (o.ip, vm_ip))
    elif o.ip:
        ip_mostrar = "%s (fija)" % o.ip
    elif vm_ip:
        ip_mostrar = "%s (DHCP)" % vm_ip
    else:
        ip_mostrar = "(DHCP; consúltela con: virsh domifaddr %s --source agent)" % o.vm_name

    print("-------------------------------------------")
    print("Máquina      : %s  (hostname: %s)" % (o.vm_name, o.host_name))
    if nota_de_parada(o, o.vm_name):
        print("Estado       : %s" % nota_de_parada(o, o.vm_name))
    print("Sistema      : %s" % descripcion_imagen(o.imagen))
    print("Disco        : %s (%s, copia COW de %s)" % (o.disco_main, o.tam_disco,
                                                       os.path.basename(o.base_img)))
    print("Red          : %s" % o.red.nombre)
    print("IP           : %s" % ip_mostrar)
    print("RAM / vCPUs  : %d MB / %d" % (o.ram_mb, o.vcpus))
    if o.extra_disks:
        print("Discos extra : %s..%s (%d × %s), ver: virsh domblklist %s" % (
            UNIDADES_EXTRA[0], UNIDADES_EXTRA[-1], len(UNIDADES_EXTRA), TAM_DISCO_EXTRA,
            o.vm_name))
    else:
        print("Discos extra : NO")
    if o.glusterfs:
        print("GlusterFS    : glusterfs-server instalado, glusterd habilitado, machine-id reseteado")
    else:
        print("GlusterFS    : NO")
    print()
    print("Acceso:")
    bloque_acceso(o, o.vm_name, vm_ip or o.ip or "IP")
    print()
    print("Para eliminarla con sus discos:  %s %s--eliminar %s"
          % (orden_provision(), prefijo_en_orden(o), o.maquina))
    print("-------------------------------------------")


def avisar_known_hosts(o, ips):
    """El DHCP reutiliza direcciones, así que es habitual que la IP de una
    máquina nueva ya figure en known_hosts con la clave de una máquina anterior:
    el aviso alarmante que explica la FAQ del manual. Aquí solo se avisa y se da
    la orden: no se toca el known_hosts del usuario."""
    kh = o.home + "/.ssh/known_hosts"
    if not os.path.isfile(kh) or not shutil.which("ssh-keygen"):
        return
    avisado = False
    for ip in ips:
        if not ip:
            continue
        if ejecutar(["ssh-keygen", "-F", ip, "-f", kh])[0] == 0:
            if not avisado:
                print()
                print("AVISO: estas IPs ya figuran en su known_hosts con la clave de otra máquina.")
                print("       Al conectar por SSH verá un aviso de seguridad. Para resolverlo:")
                avisado = True
            print('         ssh-keygen -f "%s" -R "%s"' % (kh, ip))


# --- Ficha de la máquina ---------------------------------------------------------
#
# El resumen final se guarda también en el silo, en MAQUINA-ficha.txt: los
# alumnos preguntan a menudo por esos datos (IP, contraseñas, cómo entrar). Lleva
# las contraseñas, así que solo la puede leer su dueño. --eliminar la borra con
# la máquina; solo se toca un fichero que lleve la marca de la primera línea
# (nunca uno del alumno que se llame igual).

MARCA_FICHA = "(la escribe ssoo-us provision)"


def ruta_ficha(o, maquina):
    return "%s/%s%s-ficha.txt" % (o.silo, o.prefijo_fichero, maquina)


def primera_linea_ficha(ruta):
    """La primera línea si RUTA es una ficha nuestra (un fichero, no un enlace,
    con la marca); si no, None."""
    if os.path.islink(ruta) or not os.path.isfile(ruta):
        return None
    datos = leer_bytes(ruta)
    if datos is None:
        return None
    primera = datos.split(b"\n", 1)[0].decode("utf-8", "replace")
    return primera if primera.startswith("Ficha ") and primera.endswith(MARCA_FICHA) else None


def es_ficha_nuestra(ruta):
    return primera_linea_ficha(ruta) is not None


def orden_ejecutada(o):
    """La orden con la que se creó, sin la contraseña de --ssh-pass."""
    partes, anterior = [orden_provision()], ""
    for a in o.argv:
        partes.append("••••••" if anterior == "--ssh-pass" and a != "-" else a)
        anterior = a
    return " ".join(partes)


def guardar_fichas(o, fichas, resumen):
    """fichas: [(ruta, «de la máquina X» o «del nodo X»)]. Con --no-ficha no se guarda ninguna, y se
    quita la que hubiera quedado de otra máquina con el mismo nombre."""
    if o.no_ficha:
        for ruta, _ in fichas:
            if es_ficha_nuestra(ruta):
                borrar_si_existe(ruta)
        return
    cabecera = ("Creada el %s con:\n  %s\n"
                "Si su IP es por DHCP, puede cambiar; la de ahora se la da: %s %s--listar\n\n"
                % (time.strftime("%d-%m-%Y a las %H:%M"), orden_ejecutada(o), orden_provision(),
                   prefijo_en_orden(o)))
    guardadas = []
    for ruta, de_que in fichas:
        if os.path.lexists(ruta) and not es_ficha_nuestra(ruta):
            print("AVISO: no se guarda la ficha: ya existe %s y no es de esta herramienta." % ruta)
            continue
        try:
            escribir_privado(ruta, "Ficha %s %s\n%s%s" % (de_que, MARCA_FICHA, cabecera, resumen))
        except OSError as e:
            print("AVISO: no se ha podido guardar la ficha %s: %s" % (ruta, e.strerror))
            continue
        guardadas.append(ruta)
    if len(guardadas) == 1:
        print("Estos datos quedan guardados en %s" % guardadas[0])
        print("Para verlos otra vez:  cat %s" % guardadas[0])
    elif guardadas:
        print("Estos datos quedan guardados en una ficha por nodo, en %s:" % o.silo)
        print("  %s" % "  ".join(os.path.basename(r) for r in guardadas))
        print("Para verlos otra vez:  cat %s" % guardadas[0])


def con_ficha(o, fichas, resumen):
    """Escribe el resumen (la función RESUMEN) y lo guarda en las fichas."""
    texto = io.StringIO()
    with contextlib.redirect_stdout(texto):
        resumen(o)
    sys.stdout.write(texto.getvalue())
    guardar_fichas(o, fichas, texto.getvalue())


def print_summary_base(o):
    """Resumen final de una base GlusterFS (--glusterfs)."""
    disco = os.path.basename(o.disco_main)
    orden = "%s %s" % (orden_provision(), prefijo_en_orden(o))
    print("-------------------------------------------")
    print("Imagen base GlusterFS lista")
    print()
    print("Disco        : %s (%s, %s)" % (o.disco_main, o.tam_disco,
                                         origen_disco_principal(o, o.base_img)))
    print("Contenido    : %s con glusterfs-server instalado (y las" % descripcion_imagen(o.imagen))
    print("               herramientas para formatear en xfs), glusterd habilitado, zona horaria")
    print("               Europe/Madrid y machine-id vacío")
    print("Dominio      : %s se ha eliminado; solo queda el disco" % o.vm_name)
    print()
    print("Úselo como respaldo de las copias COW de sus nodos. Con el script:")
    print("  %s--gluster-cluster --base %s" % (orden, disco))
    print("  %s--extra-disks --base %s server1 192.168.XXX.10" % (orden, disco))
    print("O a mano, desde el silo:")
    print("  cd %s && qemu-img create -f qcow2 -b %s -F qcow2 server1.qcow2 %s"
          % (o.silo, disco, o.tam_disco))
    print()
    print("IMPORTANTE: no borre ni modifique %s mientras existan copias de él." % disco)
    if not o.disco_opt:
        print("Cuando ya no lo necesite:  %s--eliminar %s" % (orden, o.maquina))
    print("-------------------------------------------")
