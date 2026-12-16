"""provision no construye sobre una imagen cloud del silo que ya se ha usado
como disco: cloud-init no llegaría a terminar sobre un sistema ya configurado."""

import os
import shutil
import subprocess
import unittest
from unittest import mock

from comun import su
from test_provision_entorno import Silo
from test_provision_gestion import libvirt_simulado

TAM_NOBLE = "3584M"     # 3,5 GiB, el tamaño de la imagen publicada


def qemu_img(*args):
    subprocess.run(["qemu-img"] + list(args), check=True, stdout=subprocess.DEVNULL)


@unittest.skipUnless(shutil.which("qemu-img"), "sin qemu-img")
class TestImagenCloudUsada(unittest.TestCase):

    def setUp(self):
        self.s = Silo("server1")
        self.imagen = self.s.ruta(su.IMAGEN_NOBLE)

    def comprobar(self, dominios=None):
        with libvirt_simulado(dominios or {}):
            su.comprobar_imagen_base(self.s.o)

    def no_sirve(self, dominios=None):
        with self.assertRaises(su.ErrorProvision) as c:
            self.comprobar(dominios)
        self.assertEqual(c.exception.codigo, 36)
        self.assertTrue(os.path.exists(self.imagen), "la imagen no se toca")
        return str(c.exception)

    def test_la_imagen_limpia_sirve(self):
        qemu_img("create", "-q", "-f", "qcow2", self.imagen, TAM_NOBLE)
        self.comprobar()

    def test_con_instantaneas(self):
        qemu_img("create", "-q", "-f", "qcow2", self.imagen, TAM_NOBLE)
        qemu_img("snapshot", "-c", "inicio", self.imagen)
        mensaje = self.no_sirve()
        self.assertIn("inicio", mensaje)
        self.assertIn("mv ", mensaje)

    def test_con_respaldo(self):
        otra = self.s.ruta("otra.qcow2")
        qemu_img("create", "-q", "-f", "qcow2", otra, TAM_NOBLE)
        qemu_img("create", "-q", "-f", "qcow2", "-b", otra, "-F", "qcow2", self.imagen)
        self.assertIn("otra.qcow2", self.no_sirve())

    def test_redimensionada(self):
        qemu_img("create", "-q", "-f", "qcow2", self.imagen, "40G")
        self.assertIn("40", self.no_sirve())

    def test_es_el_disco_de_una_maquina(self):
        qemu_img("create", "-q", "-f", "qcow2", self.imagen, TAM_NOBLE)
        mensaje = self.no_sirve({"alu0000-vieja": ("shut off", [self.imagen])})
        self.assertIn("alu0000-vieja", mensaje)
        self.assertNotIn("mv ", mensaje, "renombrarla dejaría sin disco a esa máquina")

    def test_si_cambia_la_publicada_sirve(self):
        # La que se descarga puede cambiar de tamaño de una compilación a otra:
        # si se tomara por usada, apartarla y descargarla no lo arreglaría
        for tam in ("3G", "4G", "3758096385"):
            qemu_img("create", "-q", "-f", "qcow2", self.imagen, tam)
            self.comprobar()
            os.remove(self.imagen)

    def test_es_el_disco_de_la_maquina_que_se_va_a_rehacer(self):
        self.s = Silo("--limpiar", "server1")
        su.calcular_objetivos(self.s.o)     # alu0000-server1 es objetivo de esta orden
        self.imagen = self.s.ruta(su.IMAGEN_NOBLE)
        qemu_img("create", "-q", "-f", "qcow2", self.imagen, TAM_NOBLE)
        self.assertIn("alu0000-server1", self.no_sirve(
            {"alu0000-server1": ("shut off", [self.imagen])}))

    def test_la_tiene_abierta_una_maquina_encendida(self):
        qemu_img("create", "-q", "-f", "qcow2", self.imagen, TAM_NOBLE)
        real = su.qemu_img_info

        def bloqueada(orden, ruta):
            # Sin -U, qemu-img no puede abrir una imagen que tiene abierta una máquina
            if "-U" not in orden:
                return 1, "", 'qemu-img: Could not open: Failed to get shared "write" lock\n'
            return real(orden, ruta)
        with mock.patch.object(su, "qemu_img_info", bloqueada):
            self.assertIn("una máquina encendida", self.no_sirve())

    def test_la_recien_descargada_no_se_comprueba(self):
        def descargar(o):
            qemu_img("create", "-q", "-f", "qcow2", o.base_img, "40G")
        with mock.patch.object(su, "descargar_imagen_base", side_effect=descargar):
            self.comprobar()

    def test_debian_sin_comprobar_el_tamano(self):
        s = Silo("--imagen", "debian12", "server1")
        qemu_img("create", "-q", "-f", "qcow2", s.ruta("debian12.qcow2"), "2G")
        with libvirt_simulado({}):
            su.comprobar_imagen_base(s.o)
        qemu_img("snapshot", "-c", "antes", s.ruta("debian12.qcow2"))
        with libvirt_simulado({}), self.assertRaises(su.ErrorProvision) as c:
            su.comprobar_imagen_base(s.o)
        self.assertEqual(c.exception.codigo, 36)

    def test_con_dry_run_tambien(self):
        self.s = Silo("--dry-run", "server1")
        self.imagen = self.s.ruta(su.IMAGEN_NOBLE)
        qemu_img("create", "-q", "-f", "qcow2", self.imagen, "40G")
        self.no_sirve()

    def test_en_el_cluster(self):
        self.s = Silo("--gluster-cluster")
        self.imagen = self.s.ruta(su.IMAGEN_NOBLE)
        qemu_img("create", "-q", "-f", "qcow2", self.imagen, TAM_NOBLE)
        qemu_img("snapshot", "-c", "antes", self.imagen)
        self.no_sirve()


if __name__ == "__main__":
    unittest.main()
