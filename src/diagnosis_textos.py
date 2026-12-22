# --- Secciones del manual ----------------------------------------------------
#
# Las que salen en la línea «Manual:» de cada resultado. Las del capítulo 5
# llevan su número, que solo está en el PDF, y su título, que está también en la
# web. Las de la FAQ no llevan número, que ya ha cambiado una vez (4.4.0), sino
# el título o el código del fallo (N: no he conseguido construirla a mano; P: ya
# no puedo entrar donde antes entraba). Manual 5.0.0.

SECCIONES = {
    "silo": "sección 5.2 (Silo)",
    "red": "sección 5.3 (Red virtual)",
    "preliminar": "sección 5.4.1 (Pasos preliminares)",
    "instanciar": "sección 5.4.2 (Instanciar la máquina virtual)",
    "acceso": "sección 5.4.3 (Primer acceso)",
    "faq-warning": "FAQ, «Error al ejecutar el comando ssh: Warning: remote host "
                   "identification has changed!»",
    "faq-user-data": "FAQ, fallo N3 (user-data está mal)",
    "faq-publickey": "FAQ, fallo P4 (ssh no ha podido entrar con su clave)",
    "faq-root": "FAQ, procedimiento R (Dar contraseña a root en una máquina construida a "
                "mano)",
    "faq-ip": "FAQ, fallo P1 (La máquina no responde)",
    "faq-guestfs": "FAQ, «Error al ejecutar el comando virt-customize: libguestfs error»",
    "faq-refused": "FAQ, fallo P3 (La máquina ha arrancado en modo de emergencia)",
}

# Lo que espera el manual (la imagen, la interfaz y los DNS están en base.py:
# provision los usa para generar lo que aquí se comprueba)
USUARIO_VM = "administrador"
SUDO_ESPERADO = "ALL=(ALL) NOPASSWD:ALL"
ARCHIVOS_CI = ("user-data", "meta-data", "network-config")

# Lo que se sabe del alumno y de su máquina en esta revisión, para que las
# soluciones lleven sus nombres reales (lo rellena main; si falta algo, se usa
# el marcador del manual)
CONTEXTO = {}


def _ctx(clave, defecto):
    valor = CONTEXTO.get(clave)
    return str(valor) if valor else defecto


def nombre_de_maquina():
    return "%s-%s" % (_ctx("uvus", "SU_USUARIO"), _ctx("maquina", "serverX"))


def orden_crear_disco(maquina=None):
    return ("qemu-img create %s.qcow2 -f qcow2 -b %s -F qcow2 40G"
            % (maquina or _ctx("maquina", "serverX"), IMAGEN_NOBLE))


def orden_virt_install(uvus=None, maquina=None):
    """La orden del manual (5.4.2), con los nombres del alumno."""
    uvus = uvus or _ctx("uvus", "SU_USUARIO")
    maquina = maquina or _ctx("maquina", "serverX")
    return ("virt-install --name=%s-%s --cloud-init user-data=user-data,"
            "meta-data=meta-data,network-config=network-config --ram=2048 --vcpus=2 "
            "--import --disk path=%s.qcow2 --os-variant=ubuntu24.04 --network "
            "network=%s-red --noautoconsole" % (uvus, maquina, maquina, uvus))


# --- Máquinas creadas por ssoo-us provision -----------------------------------
#
# provision deja los archivos de cloud-init de cada máquina en el silo, en
# cloudinit-DOMINIO/ (cip-user.yaml, cip-meta.yaml y, con IP fija, cip-net.yaml),
# un nombre que el manual no usa, y su ficha en MAQUINA-ficha.txt, con la orden
# con que se creó. Esas máquinas se revisan contra lo que crea provision (su
# disco, sus archivos, su RAM), y para rehacerlas se da la orden de provision:
# los pasos a mano del manual (virsh undefine --remove-all-storage y crearla
# desde la imagen noble) romperían un nodo del clúster.

ARCHIVOS_PROVISION = (("user-data", "cip-user.yaml"), ("meta-data", "cip-meta.yaml"),
                      ("network-config", "cip-net.yaml"))
MARCA_FICHA_PROVISION = "(la escribe ssoo-us provision)"


def carpeta_de_provision(directorio, nombre):
    """cloudinit-NOMBRE/ del silo, si la máquina NOMBRE la creó ssoo-us provision
    (un directorio, no un enlace, con algún cip-*.yaml); si no, None."""
    if not directorio:
        return None
    carpeta = os.path.join(directorio, "cloudinit-%s" % nombre)
    if os.path.islink(carpeta) or not os.path.isdir(carpeta):
        return None
    try:
        nombres = os.listdir(carpeta)
    except OSError:
        return None
    return carpeta if any(n.startswith("cip-") and n.endswith(".yaml")
                          for n in nombres) else None


def ficha_de_provision(directorio, maquina):
    """(primera línea, orden con que se creó) de la ficha MAQUINA-ficha.txt que
    deja provision en el silo, o (None, None) si no hay una suya."""
    ruta = os.path.join(directorio, "%s-ficha.txt" % maquina)
    if os.path.islink(ruta) or not os.path.isfile(ruta):
        return None, None
    datos = leer_bytes(ruta)
    if datos is None:
        return None, None
    lineas = datos.decode("utf-8", "replace").splitlines()
    if not lineas or not (lineas[0].startswith("Ficha ")
                          and lineas[0].endswith(MARCA_FICHA_PROVISION)):
        return None, None
    for i, linea in enumerate(lineas[1:-1], 1):
        if linea.startswith("Creada el ") and linea.endswith(" con:"):
            return lineas[0], lineas[i + 1].strip() or None
    return lineas[0], None


def marcar_de_provision(directorio, uvus, maquina, home=None, otros=()):
    """Anota en CONTEXTO si la máquina la creó provision («cluster», si es un nodo
    del clúster GlusterFS, o «suelta») y la orden de su ficha. Devuelve la
    carpeta de sus archivos de cloud-init, o None.

    La carpeta se busca en el directorio revisado y en OTROS (el silo del
    alumno, si se revisa otro directorio). Si el registro de virt-install de
    HOME tiene la última orden de esa máquina, tiene que usar esos archivos:
    la carpeta sobrevive a la máquina si se elimina con virsh, y el alumno
    puede haberla vuelto a crear a mano con el mismo nombre."""
    for clave in ("de_provision", "orden_provision", "ip_fija"):
        CONTEXTO.pop(clave, None)
    if not maquina:
        return None
    nombre = "%s-%s" % (uvus, maquina)
    carpeta = None
    for donde in [directorio] + [d for d in otros if d]:
        carpeta = carpeta_de_provision(donde, nombre)
        if carpeta:
            break
    if carpeta is None:
        return None
    if home is not None:
        intento = ultimo_intento(home, nombre)
        if intento is not None and "cloudinit-%s/cip-" % nombre not in " ".join(intento.palabras):
            return None
    primera, orden = ficha_de_provision(os.path.dirname(carpeta), maquina)
    if primera is not None:
        nodo = primera.startswith("Ficha del nodo ")
    else:   # Sin ficha (--no-ficha): los nodos formatean sus discos (fs_setup)
        datos = leer_bytes(os.path.join(carpeta, "cip-user.yaml")) or b""
        nodo = b"\nfs_setup:" in datos
    CONTEXTO.update(de_provision="cluster" if nodo else "suelta", orden_provision=orden,
                    ip_fija=os.path.isfile(os.path.join(carpeta, "cip-net.yaml")))
    return carpeta


def _orden_con_limpiar(orden):
    """La orden de la ficha, con --limpiar y sin --si: --limpiar elimina, y se
    tiene que poder confirmar antes."""
    palabras = [p for p in orden.split() if p != "--si"]
    if "--limpiar" not in palabras:
        if "provision" in palabras:
            palabras.insert(palabras.index("provision") + 1, "--limpiar")
        else:
            palabras.append("--limpiar")
    return " ".join(palabras)


def pasos_rehacer_provision(maquina):
    """Rehacer una máquina de provision: con su orden y --limpiar. En un nodo,
    --limpiar rehace los cuatro."""
    orden = CONTEXTO.get("orden_provision")
    if CONTEXTO.get("de_provision") == "cluster":
        pasos = ["Es un nodo del clúster GlusterFS que creó ssoo-us provision: no se "
                 "rehace solo. Con --limpiar, provision elimina y vuelve a crear los "
                 "cuatro nodos (server1 a server4): se pierde lo que haya en sus discos, "
                 "con sus instantáneas.",
                 "$ " + _orden_con_limpiar(orden or "ssoo-us provision --gluster-cluster")]
    else:
        pasos = ["La creó ssoo-us provision: vuélvala a crear con la misma orden y "
                 "--limpiar, que la elimina y la crea de nuevo: se pierde lo que haya en sus "
                 "discos, con sus instantáneas (la imagen base no se toca)."]
        if orden:
            pasos.append("$ " + _orden_con_limpiar(orden))
        else:
            pasos += ["$ ssoo-us provision --limpiar %s" % maquina,
                      "con las mismas opciones con que la creó."]
    if orden and "••••••" in orden:
        pasos.append("(Con su contraseña en lugar de ••••••.)")
    pasos.append("Al terminar, provision le dice cómo entrar en %s."
                 % ("los nodos" if CONTEXTO.get("de_provision") == "cluster" else "ella"))
    return PasosRehacer(pasos)


class PasosRehacer(list):
    """Los pasos para volver a crear la máquina (una lista de pasos), con lo que
    hay que corregir antes. En un informe solo se muestran enteros una vez."""
    corregir = None


def pasos_rehacer(corregir=None, uvus=None, maquina=None):
    """Los pasos para volver a crear la máquina con un disco nuevo.

    corregir: lo que hay que corregir antes (un texto), si hay algo. uvus y
    maquina: si no se indican, los de CONTEXTO."""
    uvus = uvus or _ctx("uvus", "SU_USUARIO")
    maquina = maquina or _ctx("maquina", "serverX")
    if CONTEXTO.get("de_provision"):
        # Lo que habría que corregir es de los archivos y la orden del manual:
        # provision los genera de nuevo
        return pasos_rehacer_provision(maquina)
    nombre = "%s-%s" % (uvus, maquina)
    ip = _ctx("ip", "192.168.XXX.YYY")
    pasos = ["Vuelva a crear la máquina con un disco nuevo, desde ~/imagenesMV "
             "(cd ~/imagenesMV):"]
    n = 1
    if corregir:
        pasos.append("%d. %s" % (n, corregir))
        n += 1
    pasos += ["%d. Elimine la máquina y su disco (la imagen base no se borra). Si "
              "está apagada, la primera orden dice que no está activa: no importa." % n,
              "$ virsh destroy %s" % nombre,
              "$ virsh undefine %s --remove-all-storage" % nombre,
              "%d. Cree un disco nuevo:" % (n + 1),
              "$ " + orden_crear_disco(maquina),
              "%d. Cree la máquina (es una sola línea):" % (n + 2),
              "$ " + orden_virt_install(uvus, maquina),
              "%d. Olvide la huella de la máquina anterior y, pasado un minuto, entre:"
              % (n + 3),
              "$ ssh-keygen -R %s" % ip,
              "$ ssh %s@%s" % (USUARIO_VM, ip)]
    resultado = PasosRehacer(pasos)
    resultado.corregir = corregir
    return resultado


def compactar_rehacer(resultados):
    """Los pasos para volver a crear la máquina, enteros solo la primera vez."""
    primero = None
    for r in resultados:
        if not isinstance(r.arreglo, PasosRehacer):
            continue
        if primero is None:
            primero = r
            continue
        corto = "vuelva a crear la máquina con un disco nuevo: los pasos están más " \
                "arriba, en «%s»." % primero.texto
        r.arreglo = ("%s Después, %s" % (r.arreglo.corregir, corto)
                     if r.arreglo.corregir else corto[0].upper() + corto[1:])
