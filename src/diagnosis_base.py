# --- diagnosis: resultados, informe y órdenes externas (solo lectura) ----------
#
# diagnosis solo lee: no cambia archivos, no arranca ni apaga máquinas, no
# toca silos ni redes y no muestra nunca la clave privada. Lo comprueban los
# tests de tests/test_diagnosis_solo_lee.py sobre los fuentes diagnosis*.py.

# Si José Antonio decide que la herramienta solo señale los fallos, basta con
# poner esto a False: «Cómo arreglarlo» desaparece de toda la salida.
MOSTRAR_ARREGLO = True

OK = "OK"
AVISO = "AVISO"
ERROR = "ERROR"
OMITIDA = "--"


class Resultado:
    """El resultado de una comprobación.

    estado   OK, AVISO, ERROR u OMITIDA (no comprobada: falla algo de lo que depende)
    texto    una línea con lo comprobado o lo que falla
    fallo    código del catálogo (B5, D6...), si lo hay
    detalle  líneas con datos concretos (números de línea, huellas...). En los OK
             también se muestran (por ejemplo, la orden de virt-install)
    efecto   qué pasará si no se arregla
    arreglo  cómo arreglarlo: un texto, o una lista de pasos. En la lista, los
             pasos que empiezan por «$ » son órdenes: se muestran tal cual, en
             una sola línea, para que se puedan copiar
    seccion  clave de SECCIONES (textos.py)
    """

    def __init__(self, estado, texto, fallo=None, detalle=(), efecto=None,
                 arreglo=None, seccion=None):
        self.estado = estado
        self.texto = texto
        self.fallo = fallo
        self.detalle = list(detalle)
        self.efecto = efecto
        self.arreglo = arreglo
        self.seccion = seccion

    def __repr__(self):
        return "Resultado(%s, %r, %s)" % (self.estado, self.texto, self.fallo)


def ok(texto, **kw):
    return Resultado(OK, texto, **kw)


def aviso(texto, **kw):
    return Resultado(AVISO, texto, **kw)


def error(texto, **kw):
    return Resultado(ERROR, texto, **kw)


def omitida(texto, **kw):
    return Resultado(OMITIDA, texto, **kw)


class Informe:
    """Resultados agrupados por bloques, en el orden en que se comprueban."""

    def __init__(self):
        self.bloques = []

    def bloque(self, titulo, resultados):
        self.bloques.append((titulo, list(resultados)))

    def todos(self):
        return [r for _, rs in self.bloques for r in rs]

    def cuenta(self, estado):
        return sum(1 for r in self.todos() if r.estado == estado)

    def codigo_salida(self):
        return 1 if self.cuenta(ERROR) else 0


# --- Salida ---------------------------------------------------------------

ANCHO = 78
SANGRIA = " " * 9
COLORES = {OK: "\033[32m", AVISO: "\033[33m", ERROR: "\033[31m", OMITIDA: "\033[2m"}
FIN_COLOR = "\033[0m"


def _envolver(texto, primera, resto):
    return textwrap.wrap(texto, ANCHO, initial_indent=primera,
                         subsequent_indent=resto, break_on_hyphens=False,
                         break_long_words=False) or [primera.rstrip()]


def texto_del_arreglo(arreglo):
    """El arreglo como un solo texto (para buscar en él)."""
    if arreglo is None or isinstance(arreglo, str):
        return arreglo or ""
    return "\n".join(p[2:] if p.startswith("$ ") else p for p in arreglo)


def _lineas_del_arreglo(arreglo):
    if isinstance(arreglo, str):
        return _envolver("Cómo arreglarlo: " + arreglo, SANGRIA, SANGRIA)
    lineas = [SANGRIA + "Cómo arreglarlo:"]
    for paso in arreglo:
        if paso.startswith("$ "):
            # Una orden: nunca se parte, para que se pueda copiar entera
            lineas.append(SANGRIA + "     " + paso[2:])
        else:
            # Los pasos numerados («1. ...») siguen alineados tras el número
            resto = "     " if re.match(r"^\d\. ", paso) else "  "
            lineas += _envolver(paso, SANGRIA + "  ", SANGRIA + resto)
    return lineas


def formatear_resultado(r, color=False):
    etiqueta = r.estado.ljust(7)
    if color:
        etiqueta = COLORES[r.estado] + r.estado + FIN_COLOR + " " * (7 - len(r.estado))
    texto = r.texto + (" [%s]" % r.fallo if r.fallo else "")
    lineas = _envolver(texto, "  " + "X" * 7, SANGRIA)
    lineas[0] = "  " + etiqueta + lineas[0][9:]
    for d in r.detalle:
        lineas += _envolver(d, SANGRIA, SANGRIA + "  ")
    if r.estado in (OK, OMITIDA):
        return lineas
    if r.efecto:
        lineas += _envolver("Efecto: " + r.efecto, SANGRIA, SANGRIA)
    if r.arreglo and MOSTRAR_ARREGLO:
        lineas += _lineas_del_arreglo(r.arreglo)
    if r.seccion:
        lineas += _envolver("Manual: " + SECCIONES[r.seccion], SANGRIA, SANGRIA)
    return lineas


def formatear_informe(informe, color=False):
    lineas = []
    for titulo, resultados in informe.bloques:
        lineas.append(titulo.upper())
        for r in resultados:
            lineas += formatear_resultado(r, color)
        lineas.append("")
    errores, avisos = informe.cuenta(ERROR), informe.cuenta(AVISO)
    if errores:
        lineas.append("Resultado: %d ERROR, %d AVISO. Empiece por el primer ERROR: "
                      "los demás pueden ser consecuencia suya." % (errores, avisos))
    elif avisos:
        lineas.append("Resultado: ningún ERROR y %d AVISO. Revise los avisos." % avisos)
    else:
        lineas.append("Resultado: todo correcto.")
    return lineas


def usar_color(flujo):
    return flujo.isatty() and "NO_COLOR" not in os.environ


# --- Órdenes externas -------------------------------------------------------

# Solo estas, y todas solo para leer. Cualquier otra es un error de programación.
# (ejecutar(), la de provision, no se usa en diagnosis.)
ORDENES_PERMITIDAS = ("qemu-img", "ssh-keygen", "ssh", "ssh-add", "ping",
                      "guestfish", "virt-cat", "virt-ls")

# virsh, solo para preguntar al agente QEMU de una máquina encendida (acceso.py),
# y solo estas preguntas: abrir un archivo para leerlo, leerlo y cerrarlo, y sus
# IPs. Nunca guest-exec ni escribir: así se lee el authorized_keys de la máquina
# sin apagarla.
ORDENES_AGENTE = ("guest-ping", "guest-network-get-interfaces", "guest-file-open",
                  "guest-file-read", "guest-file-close")


def orden_de_agente_permitida(argv):
    """«virsh -c URI qemu-agent-command DOMINIO --timeout N JSON», con una de
    ORDENES_AGENTE (guest-file-open, solo en modo «r»)."""
    if len(argv) != 8 or argv[:2] != ["virsh", "-c"] or argv[3] != "qemu-agent-command" \
            or argv[5] != "--timeout" or not argv[6].isdigit():
        return False
    try:
        orden = json.loads(argv[7])
    except ValueError:
        return False
    if not isinstance(orden, dict) or orden.get("execute") not in ORDENES_AGENTE:
        return False
    argumentos = orden.get("arguments") or {}
    return orden["execute"] != "guest-file-open" or argumentos.get("mode") == "r"


def terminar_con_las_senales():
    """SIGHUP (se cierra la terminal o se corta la conexión) y SIGTERM terminan
    el programa como Ctrl+C: con una excepción, para que ejecutar_lectura()
    termine la orden que tenga en marcha. El código es 128 más la señal."""
    def salir(senal, _marco):
        raise SystemExit(128 + senal)
    for senal in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(senal, salir)


def ejecutar_lectura(argv, timeout=30, entrada=None):
    """Ejecuta una orden de la lista blanca, sin teclado y con LC_ALL=C.

    entrada: texto que recibe por la entrada estándar (lo usa guestfish para
    leer sus órdenes); sin ella, la entrada es /dev/null.

    Devuelve (código, salida, errores). El código es None si la orden no existe
    o no termina a tiempo.

    La orden va en una sesión nueva, sin terminal: ni ella ni lo que lance
    desde la configuración de la cuenta (un ProxyCommand en ~/.ssh/config)
    heredan la terminal desde la que se ejecuta el programa. Si no termina a
    tiempo o el programa se interrumpe, se termina la orden con todo lo que
    haya lanzado.
    """
    if argv[0] not in ORDENES_PERMITIDAS and not orden_de_agente_permitida(argv):
        raise ValueError("orden no permitida: %s" % " ".join(argv[:4]))
    entorno = dict(os.environ, LC_ALL="C", LANG="C")
    try:
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL if entrada is None
                             else subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, env=entorno, start_new_session=True)
    except OSError:
        return None, "", ""
    with p:
        try:
            salida, errores = p.communicate(
                None if entrada is None else entrada.encode("utf-8"), timeout=timeout)
        except BaseException as e:
            # La orden encabeza su propio grupo de procesos (sesión nueva)
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
            p.wait()
            if isinstance(e, subprocess.TimeoutExpired):
                return None, "", ""
            raise
    return (p.returncode, salida.decode("utf-8", "replace"),
            errores.decode("utf-8", "replace"))
