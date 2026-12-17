"""Mensajes de error para las equivocaciones típicas de un alumno: la orden
copiada de un PDF, el hueco de la documentación copiado tal cual, una opción
mal escrita, la contraseña de --ssh-pass olvidada o la IP con su máscara."""

import unittest
from unittest import mock

from comun import su
from test_main import lanzar
from test_provision_entorno import Silo
from test_provision_opciones import opciones


def error(*argv):
    """(código, mensaje en una línea) del error de esas opciones."""
    try:
        opciones(*argv)
    except su.ErrorProvision as e:
        return e.codigo, " ".join(e.mensaje.split())
    raise AssertionError("sin error: %r" % (argv,))


class TestRayaCopiadaDeUnPdf(unittest.TestCase):

    def test_lineas_cortas(self):
        for argv in (("\u2014extra-disks", "server1"), ("SU_USUARIO-server1",),
                     ("--ssh-pass", "server1"), ("s_1",), ("--extra-disk", "s")):
            try:
                opciones(*argv)
            except su.ErrorProvision as e:
                for linea in e.mensaje.splitlines():
                    self.assertLessEqual(len(linea), 100, linea)

    def test_la_raya_se_explica(self):
        for raya in ("—", "–", "−−", "–-"):
            codigo, mensaje = error(raya + "extra-disks", "server1")
            self.assertEqual(codigo, 12, raya)
            self.assertIn("--extra-disks", mensaje, raya)
            self.assertIn("dos guiones", mensaje, raya)

    def test_tambien_en_una_opcion_con_valor(self):
        codigo, mensaje = error("—ram", "1024", "server1")
        self.assertEqual(codigo, 12)
        self.assertIn("--ram", mensaje)


class TestHuecoDeLaDocumentacion(unittest.TestCase):

    def test_su_usuario_copiado_tal_cual(self):
        for nombre in ("SU_USUARIO-server1", "USUARIO-server1", "su_usuario-server1",
                       "UVUS-server1", "SU-USUARIO-server1"):
            codigo, mensaje = error(nombre)
            self.assertEqual(codigo, 20, nombre)
            self.assertIn("se sustituye", mensaje, nombre)
            self.assertIn("server1", mensaje, nombre)

    def test_un_nombre_que_solo_lo_parece_no_lo_dice(self):
        codigo, mensaje = error("s_1")
        self.assertEqual(codigo, 20)
        self.assertNotIn("se sustituye", mensaje)

    def test_el_nombre_no_valido_recuerda_que_va_sin_usuario(self):
        self.assertIn("sin su usuario delante", error("s_1")[1])


class TestOpcionMalEscrita(unittest.TestCase):

    def test_propone_la_parecida(self):
        for mal, bien in (("--extra-disk", "--extra-disks"), ("--glusterfs-cluster",
                          "--gluster-cluster"), ("--examen-gluster", "--examen-glusterfs"),
                          ("--limpar", "--limpiar"), ("--dryrun", "--dry-run")):
            codigo, mensaje = error(mal, "server1")
            self.assertEqual(codigo, 12, mal)
            self.assertIn("¿Quería decir %s?" % bien, mensaje, mal)

    def test_sin_parecida_no_propone_nada(self):
        self.assertNotIn("Quería decir", error("--xyzzy", "server1")[1])

    def test_ayuda_en_castellano(self):
        codigo, mensaje = error("--ayuda")
        self.assertEqual(codigo, 12)
        self.assertIn("se pide con -h (o --help)", mensaje)


class TestOpcionSinSubcomando(unittest.TestCase):

    def test_una_opcion_de_provision_propone_provision(self):
        codigo, _, errores = lanzar("--extra-disks", "server1")
        self.assertEqual(codigo, 2)
        self.assertIn("ssoo-us provision --extra-disks server1", errores)

    def test_una_que_no_es_de_provision_no(self):
        _, _, errores = lanzar("--xyzzy")
        self.assertNotIn("ssoo-us provision --xyzzy", errores)


class TestSshPassSinContrasena(unittest.TestCase):

    def test_se_lleva_el_nombre_de_la_maquina(self):
        for argv in (("--ssh-pass", "server1"), ("--ssh-pass", "server1", "192.168.7.2"),
                     ("--ssh-pass", "server1", "192.168.7.2/24")):
            codigo, mensaje = error(*argv)
            self.assertEqual(codigo, 10, argv)
            self.assertIn("después de --ssh-pass", mensaje, argv)
            self.assertIn("--ssh-pass - server1", mensaje, argv)

    def test_no_repite_la_contrasena(self):
        # Puede ser una de verdad, con el nombre olvidado
        codigo, mensaje = error("--ssh-pass", "Clave.Secreta7")
        self.assertEqual(codigo, 10)
        self.assertNotIn("Clave.Secreta7", mensaje)

    def test_con_contrasena_y_nombre_no_dice_nada(self):
        o = opciones("--ssh-pass", "secreta", "server1", "192.168.7.2")
        self.assertEqual((o.maquina, o.ip), ("server1", "192.168.7.2"))


class TestIpConMascara(unittest.TestCase):

    def test_pide_quitar_la_mascara(self):
        s = Silo("server1", "192.168.7.2/24")
        with mock.patch.object(su, "ips_libres", return_value="192.168.7.2 ..."), \
                mock.patch.object(su, "remedio_ip", return_value=""):
            with self.assertRaises(su.ErrorProvision) as c:
                su.validar_ip_fija(s.o, s.o.ip)
        self.assertEqual(c.exception.codigo, 41)
        self.assertIn("sin la máscara", c.exception.mensaje)
        self.assertIn("192.168.7.2", c.exception.mensaje)


class TestAyudaDeLasImagenes(unittest.TestCase):

    def test_debian12_no_es_la_del_boletin_1(self):
        ayuda = su.texto_ayuda(opciones("--listar"))
        linea = [l for l in ayuda.splitlines() if "debian12" in l and "Debian 12" in l]
        self.assertTrue(linea)
        for l in linea:
            self.assertNotIn("boletín 1", l)




class TestIpConMascaraAlRevisar(unittest.TestCase):

    def test_diagnosis_y_acceso_piden_quitar_la_mascara(self):
        for analizar, argv in ((su.analizar_argumentos, ["--ip", "192.168.7.9/24"]),
                               (su.analizar_argumentos_acceso, ["server1", "--ip=192.168.7.9/24"])):
            with self.assertRaises(su.ErrorDeUso) as c:
                analizar(argv)
            self.assertIn("sin la máscara: 192.168.7.9", str(c.exception))


if __name__ == "__main__":
    unittest.main()
