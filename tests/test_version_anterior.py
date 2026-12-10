"""Lo que creó la versión publicada anterior sigue funcionando con esta.

tests/datos/VERSION/silo/ es lo que deja en el silo una máquina creada con esa
versión (su directorio cloud-init, con IP fija, y su ficha), generado con
tools/datos_version_anterior.py. Al publicar una versión nueva se generan los
de la que pasa a ser la anterior.
"""

import contextlib
import io
import os
import shutil
import unittest

from comun import RAIZ, su
from test_provision_entorno import Silo
from test_provision_gestion import libvirt_simulado

VERSION_ANTERIOR = "v1.7.1"
DATOS = os.path.join(RAIZ, "tests", "datos", VERSION_ANTERIOR, "silo")


class TestVersionAnterior(unittest.TestCase):

    def silo(self, *argv):
        """Un silo con lo que dejó la versión anterior y el disco de la máquina."""
        s = Silo(*argv)
        self.addCleanup(s.tmp.cleanup)
        shutil.rmtree(s.o.silo)
        shutil.copytree(DATOS, s.o.silo)
        open(s.ruta("server1.qcow2"), "w").close()
        s.o.respaldos = {}
        return s

    def test_estan_los_datos(self):
        self.assertTrue(os.path.isfile(os.path.join(DATOS, "server1-ficha.txt")))
        self.assertTrue(os.path.isfile(os.path.join(DATOS, "cloudinit-alu0000-server1",
                                                    "cip-net.yaml")))

    def test_reconoce_su_ficha(self):
        s = self.silo("--listar")
        ruta = su.ruta_ficha(s.o, "server1")
        self.assertTrue(su.es_ficha_nuestra(ruta))
        self.assertIn(" alu0000-server1 ", su.primera_linea_ficha(ruta))

    def test_eliminar_quita_la_maquina_su_ficha_y_sus_ficheros_cloud_init(self):
        s = self.silo("--si", "--eliminar", "server1")
        dominios = {"alu0000-server1": ("shut off", [s.ruta("server1.qcow2")])}
        with libvirt_simulado(dominios), contextlib.redirect_stdout(io.StringIO()):
            plan = su.planificar_eliminacion(s.o, ["server1"])
        self.assertEqual(plan.dominios, ["alu0000-server1"])
        self.assertEqual(plan.ficheros, [s.ruta("server1.qcow2")])
        self.assertEqual(plan.dirs, [s.ruta("cloudinit-alu0000-server1")])
        self.assertEqual(plan.fichas, [s.ruta("server1-ficha.txt")])

    def test_eliminar_todo_quita_su_ficha_y_sus_ficheros_cloud_init(self):
        # Aunque la máquina ya no exista
        s = self.silo("--si", "--eliminar-todo")
        with libvirt_simulado({}), contextlib.redirect_stdout(io.StringIO()):
            su.eliminar_todo(s.o)
        self.assertEqual(os.listdir(s.o.silo), [])

    def test_su_ip_fija_cuenta_como_ocupada(self):
        s = self.silo("server2", "192.168.7.20")
        dominios = {"alu0000-server1": ("running", [s.ruta("server1.qcow2")])}
        with libvirt_simulado(dominios), self.assertRaises(su.ErrorProvision) as c:
            su.comprobar_ip_en_uso(s.o, "192.168.7.20", "alu0000-server2")
        self.assertEqual(c.exception.codigo, 42)
        self.assertIn("tu máquina 'alu0000-server1'", c.exception.mensaje)


if __name__ == "__main__":
    unittest.main()
