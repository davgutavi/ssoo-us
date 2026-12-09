"""--examen-glusterfs: Podman en server4 (1.7.0). El cloud-init de cada nodo
y la línea del resumen; el resto, en tests/aceptacion/examen.bats."""

import unittest

from comun import su


def opciones(examen=True):
    o = su.Opciones({"HOME": "/h"})
    o.examen = examen
    o.prefijo_dominio = "alu0000"
    o.cluster_ips = ["192.168.7.%d" % i for i in range(10, 14)]
    o.unidades_cluster = su.UNIDADES_POSIBLES_NODO
    return o


class TestCloudInitNodos(unittest.TestCase):
    def test_solo_server4_y_solo_con_examen(self):
        for examen in (True, False):
            for host in su.CLUSTER_NODOS:
                l = su.yaml_paquetes_y_ficheros(opciones(examen), "nodo", host)
                con_podman = examen and host == "server4"
                self.assertEqual("  - podman" in l, con_podman, (examen, host))
                self.assertEqual(l[0], "package_update: %s" % ("true" if con_podman else "false"))
                # El resto del nodo, igual
                self.assertIn("manage_etc_hosts: false", l)
                self.assertIn("  - device: /dev/vdd", l)

    def test_ni_en_la_base_ni_en_una_maquina_suelta(self):
        for modo in ("gluster", "normal"):
            l = su.yaml_paquetes_y_ficheros(opciones(), modo, "server4")
            self.assertNotIn("  - podman", l)


class TestLineaPodman(unittest.TestCase):
    VM = "alu0000-server4"

    def linea(self, estado=None, parada=None):
        o = opciones()
        if estado:
            o.estado_ci[self.VM] = estado
        if parada:
            o.paradas[self.VM] = parada
        return su.linea_podman(o)

    def test_instalado_solo_si_consta(self):
        self.assertEqual(self.linea("done"), "Podman       : instalado en server4")
        for estado in ("error", "asumido", None):
            texto = self.linea(estado)
            self.assertNotIn("instalado", texto, estado)
            self.assertIn("sin confirmar (no consta que cloud-init haya terminado", texto)
            self.assertIn("podman --version", texto)

    def test_apagado_si_se_dice_eliminado_no(self):
        self.assertIn("sin confirmar", self.linea(parada="apagada"))
        self.assertIsNone(self.linea(parada="eliminada"))


if __name__ == "__main__":
    unittest.main()
