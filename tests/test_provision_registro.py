"""El registro de provision (~/.cache/ssoo-us/provision.log) y la traza de un
fallo de la herramienta (en el registro, en provision; con --depurar, en
diagnosis y acceso)."""

import contextlib
import io
import os
import stat
import tempfile
import unittest
from unittest import mock

from comun import su


class Registro(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        self.ruta = os.path.join(self.home, ".cache", "ssoo-us", "provision.log")
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(su.cerrar_registro, None)

    def leer(self):
        with open(self.ruta, encoding="utf-8") as f:
            return f.read()


class TestFichero(Registro):

    def test_permisos_y_primera_linea(self):
        su.abrir_registro(self.home, ["server1"])
        su.cerrar_registro(0)
        self.assertEqual(stat.S_IMODE(os.stat(self.ruta).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(self.ruta)).st_mode), 0o700)
        lineas = self.leer().splitlines()
        self.assertEqual(len(lineas), 2)
        self.assertRegex(lineas[0], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \[%d\] inicio: ssoo-us "
                         % os.getpid())
        self.assertIn("; orden: ssoo-us provision server1", lineas[0])
        self.assertTrue(lineas[1].endswith("] fin: código 0"))

    def test_la_contrasena_no_se_guarda(self):
        su.abrir_registro(self.home, ["--ssh-pass", "Secreta1", "--ssh-pass", "-", "server1"])
        su.cerrar_registro(0)
        texto = self.leer()
        self.assertNotIn("Secreta", texto)
        self.assertIn("--ssh-pass '***' --ssh-pass - server1", texto)

    def test_un_registro_que_ya_existe_queda_en_600(self):
        os.makedirs(os.path.dirname(self.ruta), mode=0o700)
        with open(self.ruta, "w") as f:
            f.write("antes\n")
        os.chmod(self.ruta, 0o644)
        su.abrir_registro(self.home, ["server1"])
        su.cerrar_registro(0)
        self.assertEqual(stat.S_IMODE(os.stat(self.ruta).st_mode), 0o600)
        self.assertTrue(self.leer().startswith("antes\n"))

    def test_el_asistente_no_abre_registro(self):
        o = su.Opciones({"HOME": self.home})
        with mock.patch.object(su, "validar_entorno", lambda o: None), \
                mock.patch.object(su, "asistente", lambda o: None):
            su.ejecutar_provision(o, ["--menu"])
        self.assertIsNone(su.ruta_del_registro())
        self.assertFalse(os.path.exists(self.ruta))

    def test_una_carpeta_que_ya_existe_queda_en_700(self):
        os.makedirs(os.path.dirname(self.ruta), mode=0o755)
        os.chmod(os.path.dirname(self.ruta), 0o755)
        su.abrir_registro(self.home, ["server1"])
        su.cerrar_registro(0)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(self.ruta)).st_mode), 0o700)

    def test_un_enlace_no_se_sigue(self):
        os.makedirs(os.path.dirname(self.ruta))
        destino = os.path.join(self.home, "otro")
        with open(destino, "w") as f:
            f.write("ajeno\n")
        os.symlink(destino, self.ruta)
        su.abrir_registro(self.home, ["server1"])
        su.registrar("creado el disco x")
        su.cerrar_registro(0)
        with open(destino) as f:
            self.assertEqual(f.read(), "ajeno\n")
        self.assertIsNone(su.ruta_del_registro())

    def test_se_sustituye_al_pasar_de_1_mib(self):
        os.makedirs(os.path.dirname(self.ruta), mode=0o700)
        with open(self.ruta, "w") as f:
            f.write("x" * (1024 * 1024 + 1))
        su.abrir_registro(self.home, ["server1"])
        su.cerrar_registro(0)
        self.assertEqual(os.path.getsize(self.ruta + ".1"), 1024 * 1024 + 1)
        self.assertLess(os.path.getsize(self.ruta), 1000)

    def test_sin_poder_escribir_no_pasa_nada(self):
        os.mkdir(os.path.join(self.home, ".cache"), 0o500)
        self.addCleanup(os.chmod, os.path.join(self.home, ".cache"), 0o700)
        su.abrir_registro(self.home, ["server1"])
        su.registrar("creado el disco x")
        su.cerrar_registro(0)
        self.assertIsNone(su.ruta_del_registro())
        self.assertFalse(os.path.exists(self.ruta))

    def test_varias_lineas_cada_una_con_su_marca(self):
        su.abrir_registro(self.home, ["server1"])
        su.registrar("uno\ndos")
        su.cerrar_registro(0)
        lineas = self.leer().splitlines()
        self.assertTrue(lineas[1].endswith("] uno"))
        self.assertTrue(lineas[2].endswith("] dos"))
        self.assertIn("[%d]" % os.getpid(), lineas[2])

    def test_sin_abrir_no_escribe_nada(self):
        su.registrar("creado el disco x")
        su.cerrar_registro(0)
        self.assertFalse(os.path.exists(self.ruta))


class TestFalloDeProvision(Registro):

    def provision(self, falla):
        def ejecutar(o, argv):
            su.abrir_registro(o.home, argv)
            falla()
        errores = io.StringIO()
        with mock.patch.dict(os.environ, {"HOME": self.home}), \
                mock.patch.object(su, "ejecutar_provision", ejecutar), \
                contextlib.redirect_stderr(errores):
            codigo = su.provision(["server1"])
        return codigo, errores.getvalue()

    def test_un_error_de_programacion_deja_la_traza(self):
        def falla():
            raise ValueError("algo raro")
        codigo, errores = self.provision(falla)
        self.assertEqual(codigo, 1)
        texto = self.leer()
        self.assertIn("Traceback (most recent call last):", texto)
        self.assertIn("ValueError: algo raro", texto)
        self.assertIn("fin: código 1", texto)
        self.assertIn("Avisa a tu profesor con la orden que has usado y el fichero %s"
                      % self.ruta, errores)
        self.assertNotIn("Traceback", errores)

    def test_un_error_de_provision_queda_con_su_mensaje(self):
        def falla():
            su.fallar(21, "La máquina 'x' ya existe.\nCompruébalo con: virsh list --all")
        codigo, _ = self.provision(falla)
        self.assertEqual(codigo, 21)
        texto = self.leer()
        self.assertIn("] ERROR [21] La máquina 'x' ya existe.\n", texto)
        self.assertIn("] Compruébalo con: virsh list --all\n", texto)

    def test_una_orden_externa_que_falla_nombra_el_registro(self):
        def falla():
            raise su.FalloInesperado(3)
        codigo, errores = self.provision(falla)
        self.assertEqual(codigo, 3)
        self.assertIn("el fichero %s" % self.ruta, errores)
        self.assertIn("fin: código 3", self.leer())

    def test_sin_registro_el_mensaje_de_siempre(self):
        os.mkdir(os.path.join(self.home, ".cache"), 0o500)
        self.addCleanup(os.chmod, os.path.join(self.home, ".cache"), 0o700)

        def falla():
            raise ValueError("algo raro")
        codigo, errores = self.provision(falla)
        self.assertEqual(codigo, 1)
        self.assertIn("avisa a tu profesor indicando el comando usado", errores)


class TestDepurar(unittest.TestCase):

    def fallo(self, subcomando, argv):
        def falla(argv):
            raise ValueError("algo raro")
        errores = io.StringIO()
        with mock.patch.object(su, subcomando, falla), \
                mock.patch.object(su, "terminar_con_las_senales", lambda: None), \
                contextlib.redirect_stderr(errores):
            codigo = su.main([subcomando] + argv)
        return codigo, errores.getvalue()

    def test_con_depurar_se_ve_la_traza(self):
        for subcomando in ("diagnosis", "acceso"):
            codigo, errores = self.fallo(subcomando, ["server1", "--depurar"])
            self.assertEqual(codigo, 2)
            self.assertIn("Traceback (most recent call last):", errores)
            self.assertIn("ValueError: algo raro", errores)

    def test_sin_depurar_se_dice_como_verla(self):
        for subcomando in ("diagnosis", "acceso"):
            codigo, errores = self.fallo(subcomando, ["server1"])
            self.assertEqual(codigo, 2)
            self.assertNotIn("Traceback", errores)
            self.assertIn("Para ver el detalle, repítala con --depurar.", errores)

    def test_las_dos_ordenes_aceptan_la_opcion(self):
        self.assertTrue(su.analizar_argumentos(["server1", "--depurar"])["depurar"])
        self.assertFalse(su.analizar_argumentos(["server1"])["depurar"])
        self.assertTrue(su.analizar_argumentos_acceso(["control2", "--depurar"])["depurar"])
        self.assertFalse(su.analizar_argumentos_acceso(["control2"])["depurar"])


if __name__ == "__main__":
    unittest.main()
