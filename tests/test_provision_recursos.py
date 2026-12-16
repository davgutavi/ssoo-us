"""provision no crea máquinas de más de 4096 MB o 4 vCPU (el servidor es de
todos) y se detiene antes de descargar o crear nada si al silo le quedan menos
de 2 GiB libres."""

import collections
import unittest
from unittest import mock

from comun import su
from test_provision_entorno import Silo

GIB = 1024 ** 3
Uso = collections.namedtuple("Uso", "total used free")


class TestTopeDeRecursos(unittest.TestCase):

    def codigo(self, *argv):
        with self.assertRaises(su.ErrorProvision) as c:
            Silo(*argv)
        return c.exception.codigo, str(c.exception)

    def test_hasta_el_tope_sirve(self):
        s = Silo("--ram", "4096", "--vcpus", "4", "server1")
        self.assertEqual((s.o.ram_mb, s.o.vcpus), (4096, 4))
        Silo("--gluster-cluster", "--ram", "4096", "--vcpus", "4")

    def test_mas_memoria_no(self):
        codigo, mensaje = self.codigo("--ram", "4097", "server1")
        self.assertEqual(codigo, 13)
        self.assertIn("entre 512 y 4096", mensaje)
        self.assertTrue(all(len(l) <= 90 for l in mensaje.splitlines()), mensaje)
        self.assertEqual(self.codigo("--gluster-cluster", "--ram", "64000")[0], 13)

    def test_mas_vcpus_no(self):
        codigo, mensaje = self.codigo("--vcpus", "5", "server1")
        self.assertEqual(codigo, 13)
        self.assertIn("entre 1 y 4", mensaje)
        self.assertEqual(self.codigo("--gluster-cluster", "--vcpus", "64")[0], 13)

    def test_la_ayuda_dice_el_maximo(self):
        ayuda = su.texto_ayuda(Silo("--listar").o)
        self.assertIn("como mucho 4096", ayuda)
        self.assertIn("como mucho 4)", ayuda)


class TestEspacioLibre(unittest.TestCase):
    """validar_entorno, con todo lo que va antes del espacio simulado."""

    def entorno(self, s, libre):
        """libre: los bytes libres, o la excepción que da disk_usage. Lo que
        se llegó a hacer después queda en self.vista; la ruta medida, en
        self.medida."""
        self.vista = vista = []
        medir = mock.Mock(side_effect=libre) if isinstance(libre, Exception) else \
            mock.Mock(return_value=Uso(100 * GIB, 100 * GIB - libre, libre))
        nada = mock.Mock(return_value=None)
        parches = {n: nada for n in (
            "ofrecer_crear_silo", "exigir_silo", "ofrecer_crear_clave", "comprobar_clave_publica",
            "ofrecer_crear_red", "detectar_red", "calcular_objetivos", "comprobar_base_no_objetivo",
            "comprobar_conflictos", "comprobar_ip_en_uso", "comprobar_tam_disco",
            "calcular_ips_cluster", "validar_ip_fija")}
        parches["cargar_red"] = mock.Mock(return_value=s.o.red)
        parches["virsh_ok"] = mock.Mock(return_value=True)
        parches["comprobar_imagen_base"] = mock.Mock(side_effect=lambda o: vista.append("imagen"))
        with mock.patch.multiple(su, **parches), \
                mock.patch.object(su.shutil, "which", return_value="/usr/bin/x"), \
                mock.patch.object(su.shutil, "disk_usage", medir):
            try:
                su.validar_entorno(s.o)
            finally:
                self.medida = [c.args[0] for c in medir.call_args_list]
        return vista

    def sin_espacio(self, libre, *argv):
        s = Silo(*(argv or ("server1",)))
        with self.assertRaises(su.ErrorProvision) as c:
            self.entorno(s, libre)
        self.assertEqual(c.exception.codigo, 32)
        self.assertEqual(self.vista, [], "se detiene antes de la imagen base")
        self.assertEqual(self.medida, [s.o.silo])
        return " ".join(str(c.exception).split())

    def test_con_menos_de_2_gib_se_detiene_antes_de_la_imagen(self):
        mensaje = self.sin_espacio(2 * GIB - 1)
        self.assertIn("--listar", mensaje)
        # Lo libre, hacia abajo: nunca parece que llega
        self.assertIn("quedan 1,9 GiB libres", mensaje)
        self.assertIn("al menos 2 GiB", mensaje)
        # Antes se pueden haber creado el silo, la clave o la red
        self.assertNotIn("No se ha creado nada", mensaje)
        self.assertIn("comparte", mensaje)
        self.assertIn("--limpiar", mensaje)

    def test_con_casi_nada_lo_da_en_mb(self):
        self.assertIn("quedan 0 MB libres", self.sin_espacio(1))
        self.assertIn("quedan 512 MB libres", self.sin_espacio(512 * 1024 ** 2 + 5))

    def test_si_no_se_puede_medir_sigue(self):
        for error in (FileNotFoundError(2, "no"), PermissionError(13, "no")):
            self.assertEqual(self.entorno(Silo("server1"), error), ["imagen"])

    def test_con_2_gib_sigue(self):
        self.assertEqual(self.entorno(Silo("server1"), 2 * GIB), ["imagen"])

    def test_con_dry_run_y_en_el_cluster_tambien(self):
        for argv in (("--dry-run", "server1"), ("--gluster-cluster",)):
            self.sin_espacio(GIB, *argv)

    def test_al_ver_o_eliminar_no_se_mira(self):
        for argv in (("--listar",), ("--eliminar", "server1"), ("--eliminar-todo",)):
            self.entorno(Silo(*argv), 0)


if __name__ == "__main__":
    unittest.main()
