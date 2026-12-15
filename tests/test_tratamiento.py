"""ssoo-us trata al alumno de usted, como el manual de laboratorio: en sus mensajes,
en la ayuda de los tres subcomandos y en la documentación de usuario.

Busca una lista cerrada de formas que solo son de tú (pronombres y verbos en
segunda persona). No detecta los imperativos de tú, que coinciden con formas de
tercera persona («revisa», «elimina»): esos los vigila la revisión."""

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
)
LETRA = "[A-Za-z0-9_áéíóúüñÁÉÍÓÚÜÑ]"
PATRON = re.compile(r"(?<!%s)(%s)(?!%s)" % (LETRA, "|".join(FORMAS_DE_TU), LETRA),
                    re.IGNORECASE)

DOCUMENTOS = ("README.md", "docs/provision.md", "docs/diagnosis.md")


# Mensajes de otros programas que se citan tal cual (en inglés)
CITAS = re.compile(r"host identification has changed", re.IGNORECASE)


def formas_de_tu(texto):
    return [m.group(0) for m in PATRON.finditer(CITAS.sub("", texto))]


def textos_del_codigo(ruta):
    """Las cadenas de un fuente, salvo las docstrings (no las ve el alumno)."""
    arbol = ast.parse(open(ruta, encoding="utf-8").read())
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

    def test_los_mensajes_del_programa(self):
        encontradas = []
        for ruta in sorted(glob.glob(os.path.join(RAIZ, "src", "*.py"))):
            for linea, texto in textos_del_codigo(ruta):
                for forma in formas_de_tu(texto):
                    encontradas.append("%s:%d «%s»" % (os.path.basename(ruta), linea, forma))
        self.assertEqual(encontradas, [], "formas de tú en los mensajes:\n" + "\n".join(encontradas))

    def test_la_ayuda_de_los_tres_subcomandos(self):
        for orden in ([], ["provision"], ["diagnosis"], ["acceso"]):
            salida = subprocess.run([sys.executable, PROGRAMA] + orden + ["-h"],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    universal_newlines=True).stdout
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
