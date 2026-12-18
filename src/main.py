# --- Programa principal --------------------------------------------------------

USO = """\
Uso: ssoo-us SUBCOMANDO [opciones]

Herramientas de la asignatura Sistemas Operativos (Universidad de Sevilla)
para las máquinas virtuales de los servidores de la asignatura.

Subcomandos:
  provision   crea máquinas virtuales con cloud-init (sustituye a
              ci-provision.sh). Su ayuda: ssoo-us provision -h
  diagnosis   revisa la construcción de una máquina hecha a mano y dice qué
              falla (sustituye a ci-diagnosis). Su ayuda: ssoo-us diagnosis -h
  acceso      dice por qué no puede entrar por ssh en una de sus máquinas
              y cómo arreglarlo. Su ayuda: ssoo-us acceso -h

Opciones:
  --version   muestra la versión.
  -h, --help  muestra esta ayuda.

Código de salida: el del subcomando; 2 si la orden está mal escrita.
"""

SUBCOMANDOS = ("provision", "diagnosis", "acceso")


def ruta_del_programa():
    """El archivo del programa, tal y como se lanzó (para volver a lanzarlo)."""
    return sys.argv[0] if sys.argv and sys.argv[0] not in ("", "-") else PROGRAMA


def nombre_programa():
    """Cómo se ha llamado al programa, para los mensajes: como el alumno lo
    escribió (./ssoo-us, ~/bin/ssoo-us...), salvo si lo encontró en el PATH
    (instalado en /usr/local/bin): entonces, sin la ruta («ssoo-us»), aunque
    Python reciba la ruta completa."""
    ruta = ruta_del_programa()
    nombre = os.path.basename(ruta)
    en_el_path = shutil.which(nombre)
    if en_el_path and os.path.realpath(en_el_path) == os.path.realpath(ruta):
        return nombre
    return ruta


def revisar(subcomando, argv):
    """diagnosis o acceso, que terminan siempre con un mensaje: Ctrl+C, con 130;
    un fallo de la herramienta (de libvirt, de programación…), con el 2, que es
    «no se ha podido hacer la revisión», y no con el 1 de Python, que en
    diagnosis es «algún ERROR». SIGHUP y SIGTERM salen con SystemExit
    (terminar_con_las_senales), que no se toca."""
    try:
        return (diagnosis if subcomando == "diagnosis" else acceso)(argv)
    except KeyboardInterrupt:
        print("\nInterrumpido.", file=sys.stderr)
        return 130
    except BrokenPipeError:
        # Quien leía la salida la ha cerrado (ssoo-us diagnosis | head): no es un
        # fallo de la herramienta. Lo que quede por escribir va a /dev/null, para
        # que Python no vuelva a fallar al vaciar la salida al terminar; 141 es
        # 128 más SIGPIPE, como en la shell. (communicate() ya descarta el de la
        # entrada de las órdenes que se lanzan.)
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError):
            pass
        return 141
    except Exception as e:
        causa = type(e).__name__ + (": %s" % e if str(e) else "")
        print("%s %s: la revisión no ha podido terminar por un fallo de la herramienta "
              "(%s).\nAvise al profesor con este mensaje y la orden que ha usado."
              % (PROGRAMA, subcomando, causa), file=sys.stderr)
        # Estas órdenes solo leen: no dejan registro, y repetirlas no cuesta nada
        if "--depurar" in argv:
            print(traceback.format_exc(), end="", file=sys.stderr)
        else:
            print("Para ver el detalle, repítala con --depurar.", file=sys.stderr)
        return 2


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    for flujo in (sys.stdout, sys.stderr):
        try:
            # Por líneas: así la salida y los errores se mezclan en el orden en que
            # se escriben, como en bash
            flujo.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except (AttributeError, ValueError):
            pass
    if not argv:
        print(USO, end="", file=sys.stderr)
        return 2
    primero, resto = argv[0], argv[1:]
    if primero in ("-h", "--help", "--ayuda"):
        print(USO, end="")
        return 0
    if primero == "--version":
        print("%s %s" % (PROGRAMA, VERSION))
        return 0
    if primero == "provision":
        return provision(resto)
    if primero in ("diagnosis", "acceso"):
        terminar_con_las_senales()
        return revisar(primero, resto)
    if primero.startswith("-"):
        problema = "opción desconocida: %s" % primero
    else:
        problema = "subcomando desconocido: %s" % primero
    print("%s: %s (los subcomandos son: %s)." % (PROGRAMA, problema, ", ".join(SUBCOMANDOS)),
          file=sys.stderr)
    if primero in OPCIONES_PROVISION:
        # ssoo-us --extra-disks server1: falta «provision». La contraseña de
        # --ssh-pass no se repite
        orden = [nombre_programa(), "provision"]
        for i, a in enumerate(argv):
            secreta = i > 0 and argv[i - 1] == "--ssh-pass" and a != "-"
            orden.append(shlex.quote("***" if secreta else a))
        print("¿Quería decir: %s?" % " ".join(orden), file=sys.stderr)
    print("Consulte la ayuda con: %s -h" % nombre_programa(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
