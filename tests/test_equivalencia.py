"""tools/equivalencia.py: compara siempre con ci-provision 3.0.4 y no cuenta
como diferencia el registro que ssoo-us escribe a propósito."""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

from comun import RAIZ

sys.path.insert(0, os.path.join(RAIZ, "tools"))
import equivalencia  # noqa: E402


class TestLoPropio(unittest.TestCase):

    def test_quita_el_registro_de_ssoo_us(self):
        ea = {"imagenesMV": "0o755"}
        eb = {"imagenesMV": "0o755", ".cache": "0o755", ".cache/ssoo-us": "0o700",
              ".cache/ssoo-us/provision.log": "0o600 (texto)"}
        _, eb = equivalencia.sin_lo_propio((0, "", ""), ea, eb)
        self.assertEqual(eb, ea)

    def test_no_quita_lo_que_tambien_tiene_ci_provision(self):
        ea = {".cache": "0o755", ".cache/otra": "0o644"}
        eb = {".cache": "0o700", ".cache/otra": "0o644"}
        _, eb = equivalencia.sin_lo_propio((0, "", ""), ea, eb)
        self.assertEqual(eb[".cache"], "0o700")

    def test_quita_el_bloqueo_del_silo(self):
        ea = {"imagenesMV": "0o755"}
        eb = {"imagenesMV": "0o755", "imagenesMV/.ssoo-us.lock": "0o600 (texto)"}
        _, eb = equivalencia.sin_lo_propio((0, "", ""), ea, eb)
        self.assertEqual(eb, ea)
        # Si ci-provision también lo tuviera, se compara
        ea = dict(ea, **{"imagenesMV/.ssoo-us.lock": "0o644 (texto)"})
        _, eb = equivalencia.sin_lo_propio((0, "", ""), ea, dict(eb, **{
            "imagenesMV/.ssoo-us.lock": "0o600 (texto)"}))
        self.assertEqual(eb["imagenesMV/.ssoo-us.lock"], "0o600 (texto)")

    def comparar_registros(self, a, b):
        r = equivalencia.REGISTRO
        _, eb = equivalencia.sin_lo_propio((0, "", ""), {r: a}, {r: b})
        return eb[r]

    def test_quita_las_lecturas_de_mas(self):
        a = "virsh net-info r\nvirt-install --name u-s1\nvirsh start u-s1\n"
        b = ("virsh net-info r\nvirsh list --all --name\nvirsh domblklist u-vieja --inactive\n"
             "virsh dominfo u-s1\nvirt-install --name u-s1\nvirsh domuuid u-s1\n"
             "virsh start u-s1\n")
        self.assertEqual(self.comparar_registros(a, b), a)

    def test_no_quita_lo_que_cambia_ni_lo_que_falta(self):
        a = "virsh dominfo u-s1\nvirsh start u-s1\n"
        # Otra orden que cambia algo sale como diferencia
        b = "virsh dominfo u-s1\nvirsh destroy u-s1\nvirsh start u-s1\n"
        self.assertEqual(self.comparar_registros(a, b), b)
        # Y una que hace ci-provision y no ssoo-us, aunque sea de lectura
        b = "virsh start u-s1\n"
        self.assertEqual(self.comparar_registros(a, b), b)
        # Con otro orden, tampoco
        b = "virsh start u-s1\nvirsh dominfo u-s1\n"
        self.assertNotEqual(self.comparar_registros(a, b), a)

    def test_solo_la_carpeta_del_registro(self):
        self.assertTrue(equivalencia.es_del_registro(".cache/ssoo-us/provision.log.1"))
        self.assertFalse(equivalencia.es_del_registro(".cache/ssoo-usX"))
        self.assertFalse(equivalencia.es_del_registro("imagenesMV/.cache"))


class TestReferencia(unittest.TestCase):

    def test_lee_la_version(self):
        self.assertEqual(equivalencia.version_del_script('#!/bin/bash\nVERSION="3.0.4"\n'), "3.0.4")
        self.assertIsNone(equivalencia.version_del_script('echo VERSION="3.0.4"\n'))

    def test_se_niega_con_otra_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "ci-provision.sh")
            with open(script, "w", encoding="utf-8") as f:
                f.write('#!/bin/bash\nVERSION="3.1.7"\n')
            errores = io.StringIO()
            with mock.patch.object(sys, "argv", ["equivalencia.py", script]), \
                    mock.patch.object(equivalencia, "ejecutar_caso") as ejecutar, \
                    contextlib.redirect_stderr(errores):
                self.assertEqual(equivalencia.main(), 2)
            ejecutar.assert_not_called()
            self.assertIn("3.1.7", errores.getvalue())
            self.assertIn(equivalencia.REFERENCIA, errores.getvalue())

    @unittest.skipUnless(os.path.isdir(os.path.join(RAIZ, "..", "ci-provision", ".git")),
                         "sin el repositorio de ci-provision al lado")
    def test_la_referencia_es_la_304(self):
        with tempfile.TemporaryDirectory() as tmp:
            destino = os.path.join(tmp, "ci-provision.sh")
            self.assertIsNone(equivalencia.sacar_referencia(destino))
            with open(destino, encoding="utf-8") as f:
                self.assertEqual(equivalencia.version_del_script(f.read()),
                                 equivalencia.VERSION_DE_REFERENCIA)

    def test_es_el_commit_de_los_tests_importados(self):
        with open(os.path.join(RAIZ, "tests", "aceptacion", "ci-provision.bats"),
                  encoding="utf-8") as f:
            cabecera = f.read(500)
        self.assertIn("(%s)" % equivalencia.REFERENCIA, cabecera)


if __name__ == "__main__":
    unittest.main()
