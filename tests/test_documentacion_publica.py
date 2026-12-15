"""Lo que se publica en el repositorio, que leen los alumnos: DESARROLLO.md
describe la herramienta (sin servidores concretos, fechas ni quién decidió
qué) y CHANGELOG.md tiene una entrada por versión."""

import os
import re
import shutil
import subprocess
import unittest

from comun import RAIZ, su

SERVIDORES = re.compile(r"\b(avantasia|warcry|megadeth)\b", re.IGNORECASE)
MESES = "ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic"
MESES_LARGOS = ("enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|"
                "noviembre|diciembre")
# «24-nov», «27 y 30-nov», «dic-2026», «10 de noviembre», «2026-12-03»
FECHA = re.compile(r"\b\d{1,2}(?: y \d{1,2})?-(?:%s)\b|\b(?:%s)-\d{4}\b|\b\d{1,2} de (?:%s)\b"
                   r"|\b20\d\d-\d\d-\d\d\b" % (MESES, MESES, MESES_LARGOS), re.IGNORECASE)
AUTOR = re.compile(r"\bDavid\b")
OBSERVADO = re.compile(r"\bvisto en\b", re.IGNORECASE)
# Una versión de ssoo-us (1.x.y); las de las herramientas de referencia sí se citan,
# y no se confunden con las secciones del manual (5.4.1) ni con las IP
VERSION = re.compile(r"(?<![\w.])1\.\d+\.(?:\d+|x)(?![\w.]*\d)|\bde la \d+\.\d+")
REFERENCIAS = ("`ci-diagnosis` ", "ci-diagnosis ", "`ci-provision` ", "ci-provision ",
               "ci-provision.sh ", "libvirt ", "Python ")


def versiones_de_ssoo_us(linea):
    return [m.group(0) for m in VERSION.finditer(linea)
            if not any(linea[:m.start()].endswith(r) for r in REFERENCIAS)]


def lineas(nombre):
    with open(os.path.join(RAIZ, nombre), encoding="utf-8") as f:
        return f.read().splitlines()


def versiones_del_changelog():
    return [m.group(1) for linea in lineas("CHANGELOG.md")
            for m in [re.match(r"^## (\d+\.\d+\.\d+) ", linea)] if m]


class TestDesarrollo(unittest.TestCase):

    def buscar(self, patron):
        return ["DESARROLLO.md:%d %s" % (n, linea.strip()[:80])
                for n, linea in enumerate(lineas("DESARROLLO.md"), 1) if patron.search(linea)]

    def test_no_nombra_los_servidores(self):
        self.assertEqual(self.buscar(SERVIDORES), [])

    def test_sin_fechas_ni_autor_de_las_decisiones(self):
        self.assertEqual(self.buscar(FECHA) + self.buscar(AUTOR) + self.buscar(OBSERVADO), [])

    def test_sin_versiones_de_ssoo_us(self):
        encontradas = ["DESARROLLO.md:%d %s" % (n, v)
                       for n, linea in enumerate(lineas("DESARROLLO.md"), 1)
                       for v in versiones_de_ssoo_us(linea)]
        self.assertEqual(encontradas, [])

    def test_los_detectores(self):
        for texto in ("(David, 24-nov)", "el 3-dic", "27 y 30-nov", "el 3-Dic",
                      "(libvirt 8.0, dic-2026)", "el 10 de noviembre", "el 2026-12-03"):
            self.assertTrue(FECHA.search(texto) or AUTOR.search(texto), texto)
        for texto in ("ubuntu-24.04", "server1-ficha.txt", "--no-wait", "192.168.X.0/24",
                      "mar-adentro", "2 de los 3"):
            self.assertFalse(FECHA.search(texto), texto)
        self.assertEqual(versiones_de_ssoo_us("desde la 1.7.0 y en la 1.4.x"), ["1.7.0", "1.4.x"])
        self.assertEqual(versiones_de_ssoo_us("las diferencias de la 1.7"), ["de la 1.7"])
        self.assertEqual(versiones_de_ssoo_us("de `ci-diagnosis` 1.1.0 y `ci-provision` 3.0.4, "
                                              "con libvirt 8.0.0, la IP 192.168.1.2, la "
                                              "10.1.2.3 y la sección 5.4.1"), [])
        self.assertTrue(OBSERVADO.search("(visto en la prueba)"))


class TestChangelog(unittest.TestCase):

    def test_la_version_actual_tiene_entrada(self):
        self.assertIn(su.VERSION, versiones_del_changelog())

    def test_cada_version_etiquetada_tiene_entrada(self):
        if shutil.which("git") is None or not os.path.exists(os.path.join(RAIZ, ".git")):
            self.skipTest("sin el repositorio git")
        etiquetas = subprocess.run(["git", "tag", "--list", "v*"], cwd=RAIZ, check=True,
                                   stdout=subprocess.PIPE, universal_newlines=True).stdout.split()
        self.assertTrue(etiquetas)
        faltan = [e for e in etiquetas if e[1:] not in versiones_del_changelog()]
        self.assertEqual(faltan, [])

    def test_la_fecha_de_cada_entrada_es_la_de_su_etiqueta(self):
        if shutil.which("git") is None or not os.path.exists(os.path.join(RAIZ, ".git")):
            self.skipTest("sin el repositorio git")
        salida = subprocess.run(["git", "for-each-ref", "--format=%(refname:short) "
                                 "%(creatordate:short)", "refs/tags/v*"], cwd=RAIZ, check=True,
                                stdout=subprocess.PIPE, universal_newlines=True).stdout
        fechas = dict(linea.split() for linea in salida.splitlines())
        distintas = []
        for linea in lineas("CHANGELOG.md"):
            m = re.match(r"^## (\d+\.\d+\.\d+) \((\d{4}-\d\d-\d\d)", linea)
            if m and "v" + m.group(1) in fechas and fechas["v" + m.group(1)] != m.group(2):
                distintas.append(linea)
        self.assertEqual(distintas, [])

    def test_empieza_por_lo_que_hay_sin_publicar(self):
        cabeceras = [linea for linea in lineas("CHANGELOG.md") if linea.startswith("## ")]
        self.assertEqual(cabeceras[0], "## Sin publicar")

    def test_de_la_mas_reciente_a_la_mas_antigua(self):
        versiones = [tuple(int(x) for x in v.split(".")) for v in versiones_del_changelog()]
        self.assertEqual(versiones, sorted(versiones, reverse=True))

    def test_sin_servidores_ni_autor(self):
        texto = "\n".join(lineas("CHANGELOG.md"))
        self.assertIsNone(SERVIDORES.search(texto))
        self.assertIsNone(AUTOR.search(texto))

    def test_describe_lo_que_hace_sin_compararlo_con_lo_anterior(self):
        # Sección 6 de las reglas de lo que se publica
        prohibidas = re.compile(r"\b(ya no|antes (?:se|era|daba|quedaba|hac[ií]a)|fallo|bug|fix)\b",
                                re.IGNORECASE)
        self.assertEqual([linea for linea in lineas("CHANGELOG.md") if prohibidas.search(linea)],
                         [])


if __name__ == "__main__":
    unittest.main()
