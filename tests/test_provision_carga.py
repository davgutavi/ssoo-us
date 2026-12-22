"""La carga del servidor (avisos al construir GlusterFS y en el error 70) y
la espera de la imagen base."""

import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

from comun import su
from test_provision_entorno import Silo


class TestCargaDelServidor(unittest.TestCase):

    def carga(self, loadavg=None, presion=None, nucleos=40):
        """Lo que dice carga_alta() con esos /proc/loadavg y /proc/pressure/io
        (None: el fichero no existe)."""
        with tempfile.TemporaryDirectory() as d:
            rutas = {}
            for nombre, contenido in (("loadavg", loadavg), ("io", presion)):
                rutas[nombre] = os.path.join(d, nombre)
                if contenido is not None:
                    with open(rutas[nombre], "w") as f:
                        f.write(contenido)
            with mock.patch.object(su, "RUTA_LOADAVG", rutas["loadavg"]), \
                    mock.patch.object(su, "RUTA_PRESION_IO", rutas["io"]), \
                    mock.patch.object(su.os, "cpu_count", return_value=nucleos):
                return su.carga_alta()

    @staticmethod
    def psi(avg60):
        return ("some avg10=1.00 avg60=%.2f avg300=3.00 total=123\n"
                "full avg10=0.00 avg60=0.00 avg300=0.00 total=45\n" % avg60)

    def test_con_mas_de_uno_por_nucleo_es_alta(self):
        texto = self.carga("89.10 74.25 60.00 3/1234 999\n")
        self.assertIn("carga media de 74 con 40 núcleos", texto)

    def test_con_menos_de_uno_por_nucleo_no(self):
        self.assertEqual(self.carga("12.00 39.90 30.00 3/1234 999\n"), "")

    def test_si_espera_mucho_al_disco_es_alta_aunque_la_carga_sea_baja(self):
        texto = self.carga("5.00 6.00 7.00 1/100 9\n", self.psi(45))
        self.assertIn("esperan al disco el 45 % del tiempo", texto)
        self.assertIn("carga media de 6 con 40 núcleos", texto)

    def test_con_poca_espera_y_poca_carga_no(self):
        self.assertEqual(self.carga("5.00 6.00 7.00 1/100 9\n", self.psi(30)), "")

    def test_si_no_se_puede_leer_no_dice_nada(self):
        self.assertEqual(self.carga(), "")
        self.assertEqual(self.carga("basura\n"), "")
        self.assertEqual(self.carga("89.10 74.25 60.00 3/1234 999\n", nucleos=None), "")

    def test_la_presion_rota_no_impide_la_carga(self):
        texto = self.carga("89.10 74.25 60.00 3/1234 999\n", "algo raro\n")
        self.assertIn("carga media de 74 con 40 núcleos", texto)
        self.assertNotIn("disco", texto)


class TestEsperaDeLaBase(unittest.TestCase):

    def test_la_base_espera_900_s_y_los_nodos_300(self):
        s = Silo("--gluster-cluster")   # ya valida las esperas
        self.assertEqual(s.o.esperas["WAIT_TIMEOUT"], 300)
        self.assertEqual(s.o.esperas["WAIT_TIMEOUT_BASE"], 900)

    def test_la_variable_de_entorno_manda_tambien_en_la_base(self):
        o = su.Opciones({"HOME": "/nada", "CI_PROVISION_WAIT_TIMEOUT": "7"})
        su.validar_entorno_numerico(o)
        self.assertEqual(o.esperas["WAIT_TIMEOUT_BASE"], 7)

    def base_sin_terminar(self, carga):
        s = Silo("--gluster-cluster")   # ya valida las esperas
        limites = []

        def esperar(o, vms, limite=None):
            limites.append(limite)
            return False
        with mock.patch.multiple(su, crear_maquina=mock.DEFAULT, esperar_maquinas=esperar,
                                 carga_alta=mock.Mock(return_value=carga)):
            with self.assertRaises(su.ErrorProvision) as c:
                su.crear_base_gluster(s.o, "alu0000-gluster-base", "gluster-base",
                                      s.ruta("gluster-base.qcow2"))
        self.assertEqual(c.exception.codigo, 70)
        self.assertEqual(limites, [900])
        return " ".join(str(c.exception).split())

    def test_el_70_da_la_carga_si_es_alta(self):
        mensaje = self.base_sin_terminar("carga media de 74 con 40 núcleos")
        self.assertIn("en 900s", mensaje)
        self.assertIn("muy cargado (carga media de 74 con 40 núcleos)", mensaje)
        self.assertIn("más tarde", mensaje)

    def test_el_70_sin_carga_alta_no_la_menciona(self):
        self.assertNotIn("muy cargado", self.base_sin_terminar(""))

    def test_si_no_se_apaga_el_70_da_la_carga(self):
        s = Silo("--gluster-cluster")
        s.o.estado_ci["alu0000-gluster-base"] = "done"
        with mock.patch.multiple(su, crear_maquina=mock.DEFAULT,
                                 esperar_maquinas=mock.Mock(return_value=True),
                                 apagar_maquina=mock.Mock(return_value=False),
                                 carga_alta=mock.Mock(return_value="carga media de 74 con 40 núcleos")), \
                mock.patch("sys.stdout"):
            with self.assertRaises(su.ErrorProvision) as c:
                su.crear_base_gluster(s.o, "alu0000-gluster-base", "gluster-base",
                                      s.ruta("gluster-base.qcow2"))
        self.assertEqual(c.exception.codigo, 70)
        mensaje = " ".join(str(c.exception).split())
        self.assertIn("no se ha apagado", mensaje)
        self.assertIn("muy cargado (carga media de 74 con 40 núcleos)", mensaje)


class TestLimiteDeLaEspera(unittest.TestCase):

    def test_espera_lo_que_se_le_pide(self):
        s = Silo("--gluster-cluster")
        relojes = iter([0, 4, 6, 6, 6])
        with mock.patch.multiple(su, maquina_lista=mock.Mock(return_value=False),
                                 ahora=lambda: next(relojes)), \
                mock.patch.object(su.time, "sleep"), \
                mock.patch("sys.stderr") as err, mock.patch("sys.stdout"):
            self.assertFalse(su.esperar_maquinas(s.o, ["alu0000-gluster-base"], limite=5))
        texto = "".join(str(c.args[0]) for c in err.write.call_args_list)
        self.assertIn("no ha(n) terminado en 5s", texto)


class TestCargaAlAgotarseLaEspera(unittest.TestCase):
    """Con el disco saturado después de empezar, el aviso del principio no sale."""

    CARGA = "carga media de 12 con 32 núcleos; las tareas esperan al disco el 38 % del tiempo"

    def aviso(self, carga):
        s = Silo("server1")
        relojes = iter([0, 4, 6, 6, 6])
        with mock.patch.multiple(su, maquina_lista=mock.Mock(return_value=False),
                                 ahora=lambda: next(relojes),
                                 carga_alta=mock.Mock(return_value=carga)), \
                mock.patch.object(su.time, "sleep"), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertFalse(su.esperar_maquinas(s.o, ["alu0000-server1"], limite=5))
        return " ".join(err.getvalue().split())

    def test_el_aviso_de_la_espera_da_la_carga_si_es_alta(self):
        self.assertIn("El servidor está muy cargado (%s)" % self.CARGA, self.aviso(self.CARGA))

    def test_el_aviso_de_la_espera_sin_carga_alta_no_la_menciona(self):
        self.assertNotIn("cargado", self.aviso(""))

    def error_72(self, carga, **estado):
        s = Silo("server1")
        s.o.esperadas = ["alu0000-server1"]
        for clave, valor in estado.items():
            setattr(s.o, clave, valor)
        with mock.patch.object(su, "carga_alta", return_value=carga), \
                self.assertRaises(su.ErrorProvision) as c:
            su.fallar_si_incompletas(s.o)
        self.assertEqual(c.exception.codigo, 72)
        return " ".join(c.exception.mensaje.split())

    def test_el_72_por_tiempo_da_la_carga_si_es_alta(self):
        self.assertIn("El servidor está muy cargado (%s)" % self.CARGA, self.error_72(self.CARGA))
        self.assertNotIn("cargado", self.error_72(""))

    def test_el_72_por_otra_causa_no_habla_de_la_carga(self):
        self.assertNotIn("cargado", self.error_72(
            self.CARGA, estado_ci={"alu0000-server1": "error"}))
        self.assertNotIn("cargado", self.error_72(
            self.CARGA, sustituidas_en_espera={"alu0000-server1"}))
        self.assertNotIn("cargado", self.error_72(
            self.CARGA, paradas={"alu0000-server1": "apagada"},
            paradas_en_espera={"alu0000-server1": "apagada"}))


class TestCargaConVariasMaquinas(TestCargaAlAgotarseLaEspera):

    def test_el_72_dice_de_cuales_habla(self):
        vms = ["alu0000-server1", "alu0000-server2"]
        self.assertIn("puede que solo necesiten más tiempo",
                      self.error_72(self.CARGA, esperadas=vms))
        # Una ha terminado con errores: el tiempo no la arregla
        texto = self.error_72(self.CARGA, esperadas=vms, estado_ci={vms[0]: "error"})
        self.assertIn("puede que alu0000-server2 solo necesite más tiempo", texto)


class TestAvisoAlEmpezar(unittest.TestCase):

    def test_avisa_con_la_carga_alta(self):
        with mock.patch.object(su, "carga_alta", return_value="carga media de 74 con 40 núcleos"), \
                mock.patch.object(su, "avisar") as avisar:
            su.avisar_carga()
        texto = " ".join(" ".join(map(str, c.args)) for c in avisar.call_args_list)
        self.assertIn("AVISO: el servidor está muy cargado (carga media de 74 con 40 núcleos)",
                      texto)
        self.assertIn("en otro momento", texto)

    def cluster_hasta_la_confirmacion(self, *opciones):
        """Qué se llama, y en qué orden, al empezar --gluster-cluster (se para
        en comprobar_conflictos)."""
        s = Silo("--gluster-cluster", *opciones)
        llamadas = []

        class Parada(Exception):
            pass

        def conflictos(o):
            llamadas.append("conflictos")
            raise Parada
        with mock.patch.multiple(su, avisar_carga=lambda: llamadas.append("carga"),
                                 comprobar_conflictos=conflictos):
            with self.assertRaises(Parada):
                su.ejecutar_cluster(s.o)
        return llamadas

    def test_el_cluster_avisa_de_la_carga_antes_de_la_confirmacion(self):
        self.assertEqual(self.cluster_hasta_la_confirmacion(), ["carga", "conflictos"])

    def test_con_dry_run_no_mide_la_carga(self):
        self.assertEqual(self.cluster_hasta_la_confirmacion("--dry-run"), ["conflictos"])

    def test_sin_carga_alta_calla(self):
        with mock.patch.object(su, "carga_alta", return_value=""), \
                mock.patch.object(su, "avisar") as avisar:
            su.avisar_carga()
        avisar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
