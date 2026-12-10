"""Las dependencias que necesita la suite para no omitir tests.

Sin PyYAML se omiten los tests de diagnosis que revisan la estructura de los
archivos de cloud-init, y sin prompt_toolkit los de las pantallas del
asistente. Para que eso no pase inadvertido, la suite falla. Si se quiere
lanzarla sin ellos a sabiendas: SSOO_US_TESTS_SIN_DEPENDENCIAS=1.
"""

import importlib.util
import os
import unittest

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


if __name__ == "__main__":
    unittest.main()
