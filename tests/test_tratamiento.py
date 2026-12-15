"""ssoo-us trata al alumno de usted, como el manual de laboratorio: en sus mensajes,
en la ayuda de los tres subcomandos y en la documentación de usuario.

Busca una lista cerrada de formas que solo son de tú: pronombres, verbos en
segunda persona (también en subjuntivo, «que la vuelvas a ejecutar») e
imperativos con un pronombre pegado («compruébalo», «asegúrate»). Los
imperativos sueltos («revisa», «elimina») no se buscan, porque coinciden con la
tercera persona («la orden elimina…»): esos los vigila la revisión."""

import ast
import glob
import os
import re
import subprocess
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROGRAMA = os.path.join(RAIZ, "ssoo-us")

FORMAS_DE_TU = (
    "tu", "tus", "tuya", "tuyas", "tuyo", "tuyos", "te", "ti", "contigo",
    "tienes", "puedes", "quieres", "sabes", "estás", "eres", "has", "hayas",
    "tengas", "puedas", "quieras", "uses", "necesitas", "vuelves", "pulsas",
    "contestas", "usas", "haces", "creas", "cambias", "prefieres", "ves", "vas",
    "recuerdas", "pides", "escribes", "lanzas", "das", "dejas", "quitas",
    "borras", "añades", "indicas", "eliges", "pones", "sigues", "entras",
    "conservas", "hiciste", "creaste", "cambiaste", "usaste", "escribiste",
    "pulsaste", "contestaste", "diste", "pusiste", "quisiste", "pediste",
    "tú", "usabas", "tenías", "hacías", "querías", "podías", "verás", "podrás",
    "tendrás", "sabrás", "estés", "seas", "veas", "vayas", "hagas", "pongas",
    "digas", "sepas", "vuelvas", "apagues", "arranques", "borres", "ejecutes",
    "elijas", "escribas", "entres", "pidas", "olvides", "cambies", "pulses",
    "contestes", "indiques", "añadas", "sigas", "dejes", "quites", "lances",
    "mires", "pruebes", "revises", "elimines", "esperes", "compruebes",
    "consultes", "descargues", "marques", "toques", "necesites",
)
# Imperativos de tú con pronombre pegado. En los verbos en -ar, el de tú acaba
# en -a («tómala») y el de usted en -e («tómela»); los de -er e -ir, al revés,
# así que de esos van formas concretas. Y los reflexivos en -ar: «asegúrate» (usted,
# «asegúrese»)
RAICES_AR = (
    "compruéb", "elimín", "arránc", "apág", "cré", "bórr", "tóm", "quít", "revís",
    "ejecút", "ús", "cámbi", "consúlt", "descárg", "indíc", "regístr", "mapé",
    "cópi", "guárd", "mír", "pruéb", "márc", "desmárc", "déj", "lánz", "intént",
    "inténtal", "actualíz", "edít", "reinícia", "arránqu", "pás", "llév",
)
CON_PRONOMBRE = (
    r"(?:%s)a(?:lo|la|los|las|le|les)" % "|".join(RAICES_AR),
    r"(?:escríb|ábr|añád|elíg|repít|síg|léel|ház|pón|dím)e?(?:lo|la|los|las|le|les|me)",
    r"(?:hazlo|hazla|ponlo|ponla|ponle|dime|vete)",
    r"%s*[áéíóú]%s*ate" % ("[a-zñ]", "[a-zñ]"),
)
LETRA = "[A-Za-z0-9_áéíóúüñÁÉÍÓÚÜÑ]"
PATRON = re.compile(r"(?<!%s)(%s)(?!%s)" % (LETRA, "|".join(FORMAS_DE_TU + CON_PRONOMBRE),
                                             LETRA),
                    re.IGNORECASE)

DOCUMENTOS = ("README.md", "docs/provision.md", "docs/diagnosis.md", "CHANGELOG.md")


# Mensajes de otros programas que se citan tal cual (en inglés)
CITAS = re.compile(r"host identification has changed", re.IGNORECASE)


def formas_de_tu(texto):
    return [m.group(0) for m in PATRON.finditer(CITAS.sub("", texto))]


def textos_del_codigo(ruta):
    """Las cadenas de un fuente, salvo las docstrings (no las ve el alumno)."""
    with open(ruta, encoding="utf-8") as f:
        arbol = ast.parse(f.read())
    docstrings = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, (ast.Module, ast.FunctionDef, ast.ClassDef)) and nodo.body:
            primero = nodo.body[0]
            if isinstance(primero, ast.Expr) and isinstance(primero.value, ast.Constant):
                docstrings.add(id(primero.value))
    for nodo in ast.walk(arbol):
        if (isinstance(nodo, ast.Constant) and isinstance(nodo.value, str)
                and id(nodo) not in docstrings):
            yield nodo.lineno, nodo.value


class TestTratamientoDeUsted(unittest.TestCase):

    def test_el_detector_distingue_tu_de_usted(self):
        self.assertEqual(formas_de_tu("Si tienes tu clave, puedes entrar."),
                         ["tienes", "tu", "puedes"])
        self.assertEqual(formas_de_tu("Si tiene su clave, puede entrar."), [])
        self.assertEqual(formas_de_tu("te lo dice; la orden lo hace"), ["te"])
        self.assertEqual(formas_de_tu("detener, tecla, tuerca, hastío, estás"), ["estás"])
        self.assertEqual(formas_de_tu("WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!"), [])
        self.assertEqual(formas_de_tu("Hazlo tú: compruébalo, elimínala y asegúrate; "
                                      "escríbelo, que la vuelvas a ejecutar"),
                         ["Hazlo", "tú", "compruébalo", "elimínala", "asegúrate",
                          "escríbelo", "vuelvas"])
        self.assertEqual(formas_de_tu("Hágalo usted: compruébelo, elimínela y asegúrese; "
                                      "escríbalo, que la vuelva a ejecutar. Tómela, "
                                      "arránquela, descárguela."), [])

    def test_los_mensajes_del_programa(self):
        encontradas = []
        for ruta in sorted(glob.glob(os.path.join(RAIZ, "src", "*.py"))):
            for linea, texto in textos_del_codigo(ruta):
                for forma in formas_de_tu(texto):
                    encontradas.append("%s:%d «%s»" % (os.path.basename(ruta), linea, forma))
        self.assertEqual(encontradas, [],
                         "formas de tú en los mensajes:\n" + "\n".join(encontradas))

    def test_la_ayuda_de_los_tres_subcomandos(self):
        for orden in ([], ["provision"], ["diagnosis"], ["acceso"]):
            salida = subprocess.run([sys.executable, PROGRAMA] + orden + ["-h"],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    universal_newlines=True, check=False).stdout
            with self.subTest(orden=orden):
                self.assertEqual(formas_de_tu(salida), [])

    def test_la_documentacion_de_usuario(self):
        encontradas = []
        for doc in DOCUMENTOS:
            with open(os.path.join(RAIZ, doc), encoding="utf-8") as f:
                for n, linea in enumerate(f, 1):
                    for forma in formas_de_tu(linea):
                        encontradas.append("%s:%d «%s»" % (doc, n, forma))
        self.assertEqual(encontradas, [], "formas de tú en la documentación:\n"
                         + "\n".join(encontradas))


if __name__ == "__main__":
    unittest.main()
