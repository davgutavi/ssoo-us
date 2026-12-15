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
FECHA = re.compile(r"\b\d{1,2}(?: y \d{1,2})?-(?:%s)\b" % MESES)
AUTOR = re.compile(r"\bDavid\b")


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
        self.assertEqual(self.buscar(FECHA) + self.buscar(AUTOR), [])

    def test_el_detector_de_fechas(self):
        for texto in ("(David, 24-nov)", "el 3-dic", "27 y 30-nov"):
            self.assertTrue(FECHA.search(texto) or AUTOR.search(texto), texto)
        for texto in ("ubuntu-24.04", "server1-ficha.txt", "--no-wait"):
            self.assertFalse(FECHA.search(texto), texto)


class TestChangelog(unittest.TestCase):

    def test_la_version_actual_tiene_entrada(self):
        self.assertIn(su.VERSION, versiones_del_changelog())

    def test_cada_version_etiquetada_tiene_entrada(self):
        if shutil.which("git") is None or not os.path.isdir(os.path.join(RAIZ, ".git")):
            self.skipTest("sin el repositorio git")
        etiquetas = subprocess.run(["git", "tag", "--list", "v*"], cwd=RAIZ, check=True,
                                   stdout=subprocess.PIPE, universal_newlines=True).stdout.split()
        self.assertTrue(etiquetas)
        faltan = [e for e in etiquetas if e[1:] not in versiones_del_changelog()]
        self.assertEqual(faltan, [])

    def test_de_la_mas_reciente_a_la_mas_antigua(self):
        versiones = [tuple(int(x) for x in v.split(".")) for v in versiones_del_changelog()]
        self.assertEqual(versiones, sorted(versiones, reverse=True))

    def test_sin_servidores_ni_autor(self):
        texto = "\n".join(lineas("CHANGELOG.md"))
        self.assertIsNone(SERVIDORES.search(texto))
        self.assertIsNone(AUTOR.search(texto))


if __name__ == "__main__":
    unittest.main()
