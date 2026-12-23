# --- provision: libvirt por virsh ------------------------------------------------
#
# provision habla con libvirt con «virsh», como ci-provision.sh: los tests de
# aceptación lo simulan (tests/aceptacion/mocks/virsh) y cuentan sus llamadas.
# Todas pasan por ejecutar(), con LIBVIRT_DEFAULT_URI=qemu:///system, y sin
# terminal: si la hay y el usuario no es root, virsh lanza pkttyagent (pediría la
# contraseña de un administrador) y espera a que esté listo. Con la orden en
# segundo plano («&», o Ctrl+Z y «bg»), el sistema los detiene a los dos, y a
# ssoo-us con ellos, al tocar pkttyagent la terminal.


# Límite de cada orden, en segundos: si libvirt no contesta, no se espera sin fin.
# La instantánea del examen copia el estado de la máquina y tarda más.
VIRSH_LIMITE = 60
VIRSH_LIMITE_LARGO = {"snapshot-create-as": 300}


def virsh(*argumentos):
    """(código, salida, errores) de «virsh ARGUMENTOS». Si no contesta en su
    límite (CI_PROVISION_VIRSH_TIMEOUT en los tests), LibvirtNoContesta (38)."""
    limite = (int(os.environ.get("CI_PROVISION_VIRSH_TIMEOUT") or 0)
              or VIRSH_LIMITE_LARGO.get(argumentos[0], VIRSH_LIMITE))
    try:
        resultado = ejecutar(["virsh"] + list(argumentos), timeout=limite, sin_terminal=True)
    except TiempoAgotado:
        raise LibvirtNoContesta(argumentos[0], limite)
    # Toda máquina que se elimina pasa por aquí
    if argumentos[0] == "undefine" and resultado[0] == 0:
        registrar("eliminada la máquina %s" % argumentos[1])
    return resultado


# Al eliminar una máquina se eliminan también sus instantáneas, su estado guardado
# (virsh managedsave, el «Guardar» de virt-manager), sus puntos de control y su
# NVRAM: con cualquiera de ellos, «virsh undefine» sin la opción se niega
OPCIONES_UNDEFINE = ("--snapshots-metadata", "--managed-save", "--checkpoints-metadata",
                     "--nvram")


def orden_undefine(dominio):
    """La orden para eliminar a mano la definición de DOMINIO."""
    return "virsh undefine %s %s" % (dominio, " ".join(OPCIONES_UNDEFINE))


def virsh_ok(*argumentos):
    """¿Ha terminado bien «virsh ARGUMENTOS»? (Si no contesta a tiempo, error 38.)"""
    return virsh(*argumentos)[0] == 0


def virsh_salida(*argumentos):
    """La salida de «virsh ARGUMENTOS», o cadena vacía si falla («|| true»). Si
    no contesta a tiempo, error 38 (no cuenta como fallo)."""
    codigo, salida, _ = virsh(*argumentos)
    return salida if codigo == 0 else ""


def virsh_lectura(*argumentos):
    """La salida de «virsh ARGUMENTOS», o None si falla (y error 38 si no
    contesta a tiempo). Para lo que decide qué se puede borrar: ahí un fallo no
    puede leerse como una respuesta vacía."""
    codigo, salida, _ = virsh(*argumentos)
    return salida if codigo == 0 else None


def lineas_no_vacias(texto):
    return [linea for linea in texto.split("\n") if linea]


def dominios_del_servidor():
    """Todos los dominios (virsh list --all --name), en su orden. Si virsh
    falla, error 38: sin la lista no se sabe qué discos están en uso."""
    salida = virsh_lectura("list", "--all", "--name")
    if salida is None:
        fallar(38, "No se ha podido preguntar a libvirt qué máquinas hay en el servidor (ha "
                   "fallado «virsh list --all»),\nasí que no se sigue adelante. Vuelva a "
                   "intentarlo dentro de un rato; si sigue pasando,\navise a su profesor.")
    return lineas_no_vacias(salida)


def fuentes_de_domblklist(salida, admitir_guion=False):
    """Segunda columna de «virsh domblklist» tras las dos líneas de cabecera.
    Sin admitir_guion, solo las rutas absolutas (awk '$2 ~ /^\\//'); con él,
    todo lo que no sea «-» (las unidades sin medio)."""
    fuentes = []
    for linea in salida.split("\n")[2:]:
        campos = linea.split()
        if len(campos) < 2:
            continue
        if admitir_guion and campos[1] != "-":
            fuentes.append(campos[1])
        elif not admitir_guion and campos[1].startswith("/"):
            fuentes.append(campos[1])
    return fuentes


def discos_persistentes(dominio, admitir_guion=False):
    """Fuentes de los discos de la definición persistente de un dominio. Si
    virsh falla, ninguna si el dominio ya no existe (otro usuario puede
    eliminar su máquina mientras tanto) y, si sigue existiendo, error 38."""
    salida = virsh_lectura("domblklist", dominio, "--inactive")
    if salida is None:
        if dominio not in dominios_del_servidor():
            return []
        fallar(38, "No se ha podido preguntar a libvirt qué discos usa la máquina '%s' (ha "
                   "fallado «virsh domblklist»),\nasí que no se sigue adelante. Vuelva a "
                   "intentarlo dentro de un rato; si sigue pasando,\navise a su profesor."
               % dominio)
    return fuentes_de_domblklist(salida, admitir_guion)


def red_existe(nombre):
    return virsh_ok("net-info", nombre)


def red_activa(nombre):
    """awk '/^Active:/ { print $2 }' de «virsh net-info» == yes."""
    for linea in virsh_salida("net-info", nombre).split("\n"):
        if linea.startswith("Active:"):
            campos = linea.split()
            return len(campos) > 1 and campos[1] == "yes"
    return False


def obtener_ip_agente(vm):
    """La primera IPv4 no local que reporta el guest agent, o "" si el agente
    no responde todavía."""
    for linea in virsh("domifaddr", vm, "--source", "agent")[1].split("\n"):
        campos = linea.split()
        if len(campos) >= 4 and campos[2] == "ipv4" and not campos[3].startswith("127."):
            return campos[3].split("/")[0]
    return ""


def on_reboot_vivo(vm):
    """on_reboot de la definición con la que se está ejecutando la máquina."""
    return "\n".join(re.findall(r"<on_reboot>([a-z-]*)</on_reboot>", virsh("dumpxml", vm)[1]))


# Expulsión del medio de cloud-init
#
# virt-install genera una ISO efímera en /var/lib/libvirt/boot/ con la
# configuración de cloud-init y la deja enganchada como CD-ROM. libvirt borra
# ese fichero más adelante, pero la referencia permanece en la definición de la
# máquina. Si se toma una instantánea mientras la referencia sigue ahí, al
# revertirla falla con "Cannot access storage file" (fallo S1 de la FAQ).
# Expulsando el medio en cuanto la máquina está configurada, las instantáneas
# que tome después el alumno ya no pueden heredar el problema.

def cloudinit_unidad(vm):
    """La unidad que tiene enganchada la ISO de cloud-init, mirando tanto la
    definición activa como la persistente, o "" si no hay ninguna."""
    salida = virsh("domblklist", vm)[1] + virsh("domblklist", vm, "--inactive")[1]
    for linea in salida.split("\n"):
        campos = linea.split()
        if len(campos) >= 2 and campos[1].endswith("cloudinit.iso"):
            return campos[0]
    return ""


def eject_cloudinit_media(o, vm):
    unidad = cloudinit_unidad(vm)
    if not unidad:
        o.expulsados.add(vm)
        return
    # Por separado sobre cada definición: según el momento, libvirt ya puede
    # haber limpiado una de las dos por su cuenta, y entonces esa llamada falla
    # ('The disk device doesn't have media') aunque la otra sea necesaria y
    # posible. En una sola llamada con --live --config fallarían las dos.
    virsh("change-media", vm, unidad, "--eject", "--live")
    virsh("change-media", vm, unidad, "--eject", "--config")
    # Lo que decide es el estado final, no el código de los intentos
    if not cloudinit_unidad(vm):
        o.expulsados.add(vm)
        print("✔ Medio de cloud-init expulsado de %s: ya puede tomar instantáneas." % vm)
    else:
        print("AVISO: no se ha podido expulsar el medio de cloud-init de %s (unidad %s)."
              % (vm, unidad), file=sys.stderr)
        print("       Apague la máquina antes de tomar instantáneas.", file=sys.stderr)
