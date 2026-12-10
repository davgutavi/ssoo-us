"""Las dependencias que necesita la suite para no omitir tests.

Sin PyYAML se omiten los tests de diagnosis que revisan la estructura de los
archivos de cloud-init, y sin prompt_toolkit los de las pantallas del
asistente. Para que eso no pase inadvertido, la suite falla. Si se quiere
lanzarla sin ellos a sabiendas: SSOO_US_TESTS_SIN_DEPENDENCIAS=1.
"""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

from comun import RAIZ

DEPENDENCIAS = {"yaml": "PyYAML", "prompt_toolkit": "prompt_toolkit"}


class TestDependencias(unittest.TestCase):

    def test_estan_las_dependencias_de_los_tests(self):
        faltan = [nombre for modulo, nombre in sorted(DEPENDENCIAS.items())
                  if importlib.util.find_spec(modulo) is None]
        if faltan and os.environ.get("SSOO_US_TESTS_SIN_DEPENDENCIAS") == "1":
            self.skipTest("sin %s (SSOO_US_TESTS_SIN_DEPENDENCIAS=1)" % ", ".join(faltan))
        self.assertEqual(faltan, [], "Faltan %s: una parte de la suite se omitiría. Lánzala con "
                                     "el Python de .venv (ver DESARROLLO.md) o, a sabiendas, con "
                                     "SSOO_US_TESTS_SIN_DEPENDENCIAS=1." % ", ".join(faltan))


class TestComprobarEntorno(unittest.TestCase):
    """tools/comprobar_entorno.sh, con un PATH de órdenes de mentira."""

    def comprobar(self, ordenes, version_bash="5"):
        with tempfile.TemporaryDirectory() as tmp:
            for orden in ordenes:
                with open(os.path.join(tmp, orden), "w") as f:
                    f.write("#!/bin/sh\n")
                os.chmod(os.path.join(tmp, orden), 0o755)
            with open(os.path.join(tmp, "bash"), "w") as f:
                f.write("#!/bin/sh\necho %s\n" % version_bash)
            os.chmod(os.path.join(tmp, "bash"), 0o755)
            os.symlink("/usr/bin/dirname", os.path.join(tmp, "dirname"))
            entorno = {"PATH": tmp, "SSOO_US_PYTHON": sys.executable}
            p = subprocess.run(["/bin/bash", os.path.join(RAIZ, "tools", "comprobar_entorno.sh")],
                               env=entorno, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               universal_newlines=True)
        return p.returncode, p.stdout + p.stderr

    def test_completo(self):
        codigo, salida = self.comprobar(["qemu-img", "jq", "ssh-keygen", "script"])
        self.assertEqual((codigo, salida), (0, "Entorno de tests completo.\n"))

    def test_dice_lo_que_falta(self):
        codigo, salida = self.comprobar(["qemu-img", "ssh-keygen"], version_bash="3")
        self.assertEqual(codigo, 1)
        for falta in ("jq en el PATH", "script en el PATH", "bash 4 o posterior"):
            self.assertIn(falta, salida)
        self.assertNotIn("qemu-img en el PATH", salida)

    def test_requirements_fija_las_dependencias_de_python(self):
        with open(os.path.join(RAIZ, "requirements-dev.txt"), encoding="utf-8") as f:
            lineas = [l.strip() for l in f if l.strip() and not l.startswith("#")]
        self.assertTrue(all("==" in l for l in lineas), lineas)
        self.assertLessEqual(set(DEPENDENCIAS.values()), {l.split("==")[0] for l in lineas})


if __name__ == "__main__":
    unittest.main()
