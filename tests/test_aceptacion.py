"""El arnés de aceptación (tests/aceptacion) y la convivencia de los fuentes."""

import ast
import os
import re
import unittest

from comun import RAIZ, leer

ACEPTACION = os.path.join(RAIZ, "tests", "aceptacion")


class TestArnes(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.nombres = re.findall(r'^@test "(.*)" \{$',
                                 leer(os.path.join(ACEPTACION, "ci-provision.bats")), re.M)
        cls.del_asistente = re.findall(r'^@test "(.*)" \{$',
                                       leer(os.path.join(ACEPTACION, "asistente.bats")), re.M)
        cls.de_silo_red = re.findall(r'^@test "(.*)" \{$',
                                     leer(os.path.join(ACEPTACION, "silo-red.bats")), re.M)

        cls.de_espera = re.findall(r'^@test "(.*)" \{$',
                                   leer(os.path.join(ACEPTACION, "espera.bats")), re.M)
        cls.de_examen = re.findall(r'^@test "(.*)" \{$',
                                   leer(os.path.join(ACEPTACION, "examen.bats")), re.M)
        cls.de_marcha_atras = re.findall(r'^@test "(.*)" \{$',
                                         leer(os.path.join(ACEPTACION, "marcha-atras.bats")), re.M)
        cls.de_base_nueva = re.findall(r'^@test "(.*)" \{$',
                                       leer(os.path.join(ACEPTACION, "base-nueva.bats")), re.M)
        cls.de_simultaneas = re.findall(r'^@test "(.*)" \{$',
                                        leer(os.path.join(ACEPTACION, "simultaneas.bats")), re.M)
        cls.del_registro = re.findall(r'^@test "(.*)" \{$',
                                      leer(os.path.join(ACEPTACION, "registro.bats")), re.M)

    def test_156_tests(self):
        self.assertEqual(len(self.nombres), 156)
        self.assertEqual(len(set(self.nombres)), 156, "hay nombres de test repetidos")

    def test_los_del_asistente(self):
        self.assertEqual(len(self.del_asistente), 13)
        self.assertTrue(all(n.startswith("ssoo-us asistente: ") for n in self.del_asistente))

    def test_los_de_silo_y_red(self):
        self.assertEqual(len(self.de_silo_red), 14)
        self.assertTrue(all(n.startswith("ssoo-us ") for n in self.de_silo_red))

    def test_los_de_la_espera(self):
        self.assertEqual(len(self.de_espera), 15)
        self.assertTrue(all(n.startswith("ssoo-us ") for n in self.de_espera))

    def test_los_del_examen(self):
        self.assertEqual(len(self.de_examen), 36)
        self.assertTrue(all(n.startswith("ssoo-us ") for n in self.de_examen))

    def test_los_de_la_marcha_atras(self):
        self.assertEqual(len(self.de_marcha_atras), 15)
        self.assertTrue(all(n.startswith("ssoo-us ") for n in self.de_marcha_atras))

    def test_los_de_la_base_nueva(self):
        self.assertEqual(len(self.de_base_nueva), 18)
        self.assertTrue(all(n.startswith("ssoo-us ") for n in self.de_base_nueva))

    def test_los_de_ejecuciones_simultaneas(self):
        self.assertEqual(len(self.de_simultaneas), 10)
        self.assertTrue(all(n.startswith("ssoo-us ") for n in self.de_simultaneas))

    def test_los_del_registro(self):
        self.assertEqual(len(self.del_registro), 8)
        self.assertTrue(all(n.startswith("ssoo-us ") for n in self.del_registro))

    def test_aceptacion_sh_los_lanza_todos(self):
        guion = leer(os.path.join(RAIZ, "tools", "aceptacion.sh"))
        for fichero in sorted(os.listdir(ACEPTACION)):
            if fichero.endswith(".bats"):
                self.assertIn("tests/aceptacion/%s" % fichero, guion)

    def test_cada_test_en_una_fase(self):
        fases = {}
        for linea in leer(os.path.join(ACEPTACION, "fases.txt")).splitlines():
            if not linea or linea.startswith("#"):
                continue
            fase, nombre = linea.split("\t")
            self.assertIn(fase, "0123456", linea)
            self.assertNotIn(nombre, fases, "repetido en fases.txt: %s" % nombre)
            fases[nombre] = fase
        self.assertEqual(set(fases), set(self.nombres) | set(self.del_asistente)
                         | set(self.de_silo_red) | set(self.de_espera)
                         | set(self.de_examen) | set(self.de_marcha_atras)
                         | set(self.de_base_nueva) | set(self.de_simultaneas)
                         | set(self.del_registro))

    def test_envoltorio(self):
        envoltorio = os.path.join(ACEPTACION, "ssoo-us-provision")
        self.assertTrue(os.access(envoltorio, os.X_OK))
        self.assertIn('provision "$@"', leer(envoltorio))

    def test_helpers_usa_el_envoltorio(self):
        helpers = leer(os.path.join(ACEPTACION, "helpers.bash"))
        self.assertIn('SCRIPT="$ACEPTACION_DIR/ssoo-us-provision"', helpers)
        self.assertNotIn("ci-provision.sh\"", helpers)


class TestFuentes(unittest.TestCase):

    def test_ningun_nombre_definido_en_dos_fuentes(self):
        # Los fuentes comparten el espacio de nombres: un nombre repetido en
        # otro fuente sustituiría al primero sin avisar (p. ej. error() de
        # ci-provision y error() de ci-diagnosis)
        dueno = {}
        directorio = os.path.join(RAIZ, "src")
        for archivo in sorted(os.listdir(directorio)):
            if not archivo.endswith(".py"):
                continue
            arbol = ast.parse(leer(os.path.join(directorio, archivo)))
            for nodo in arbol.body:
                if isinstance(nodo, (ast.FunctionDef, ast.ClassDef)):
                    nombres = [nodo.name]
                elif isinstance(nodo, ast.Assign):
                    nombres = [t.id for t in nodo.targets if isinstance(t, ast.Name)]
                else:
                    continue
                for nombre in nombres:
                    self.assertNotIn(nombre, dueno, "%s está en %s y en %s"
                                     % (nombre, dueno.get(nombre), archivo))
                    dueno[nombre] = archivo


if __name__ == "__main__":
    unittest.main()
