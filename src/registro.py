# --- Registro de provision -------------------------------------------------------
#
# Lo que hace cada ejecución de provision, en ~/.cache/ssoo-us/provision.log
# (en la cuenta del alumno, fuera del silo: libvirt recorre el silo como
# almacén de discos): la orden, cada máquina, disco y carpeta que crea o
# elimina, en el momento de hacerlo, el código de salida y, en un fallo
# inesperado, la traza. Es lo que el alumno envía al profesor si algo falla.
#
# Una línea por hecho, con fecha, hora y PID (dos órdenes a la vez escriben en
# el mismo fichero; cada línea va en una sola escritura con O_APPEND). Al pasar
# de REGISTRO_LIMITE se renombra a provision.log.1, que sustituye al anterior.
# El registro nunca hace fallar una orden: si no se puede escribir, no hay.
# Es un estado del proceso (no de Opciones) porque lo usan funciones que no
# reciben las opciones, como borrar_si_existe() o virsh().

REGISTRO_LIMITE = 1024 * 1024
_REGISTRO = {"fd": None, "ruta": None}


def orden_para_el_registro(argv):
    """La orden, con la contraseña de --ssh-pass cambiada por *** («-», que
    la pide por teclado, se deja: no es la contraseña). «--ssh-pass=X» no
    llega aquí: analizar_opciones lo rechaza (error 12)."""
    partes, ocultar = [], False
    for a in argv:
        if ocultar and a != "-":
            a = "***"
        ocultar = a == "--ssh-pass"
        partes.append(shlex.quote(a))
    return " ".join(["%s provision" % PROGRAMA] + partes)


def abrir_registro(home, argv):
    """Empieza el registro de esta ejecución con su primera línea. Sin
    seguir enlaces simbólicos, con 700 en la carpeta y 600 en el fichero."""
    cerrar_registro(None)
    ruta = os.path.join(home, ".cache", "ssoo-us", "provision.log")
    try:
        os.makedirs(os.path.dirname(ruta), mode=0o700, exist_ok=True)
        os.chmod(os.path.dirname(ruta), 0o700)   # también si ya existía
        try:
            datos = os.lstat(ruta)
            if stat.S_ISREG(datos.st_mode) and datos.st_size > REGISTRO_LIMITE:
                os.replace(ruta, ruta + ".1")
        except FileNotFoundError:
            pass
        fd = os.open(ruta, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError:
        return
    try:
        os.fchmod(fd, 0o600)
    except OSError:
        pass
    _REGISTRO.update(fd=fd, ruta=ruta)
    registrar("inicio: %s %s en %s; orden: %s" % (
        PROGRAMA, VERSION, os.uname().nodename.split(".")[0], orden_para_el_registro(argv)))


def registrar(texto):
    """Añade TEXTO al registro, si lo hay; cada línea, con su marca."""
    fd = _REGISTRO["fd"]
    if fd is None:
        return
    marca = "%s [%d] " % (time.strftime("%Y-%m-%d %H:%M:%S"), os.getpid())
    datos = "".join(marca + linea + "\n" for linea in texto.rstrip("\n").split("\n"))
    try:
        os.write(fd, datos.encode("utf-8", "replace"))
    except OSError:
        cerrar_registro(None)


def ruta_del_registro():
    """La ruta del registro de esta ejecución, o None si no hay."""
    return _REGISTRO["ruta"]


def cerrar_registro(codigo):
    """Termina el registro con el código de salida (None: sin última línea)."""
    if codigo is not None:
        registrar("fin: código %d" % codigo)
    fd = _REGISTRO["fd"]
    _REGISTRO.update(fd=None, ruta=None)
    if fd is not None:
        try:
            os.close(fd)
        except OSError:
            pass
