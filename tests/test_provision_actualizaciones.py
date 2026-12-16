"""Las máquinas que crea provision tienen desactivadas las actualizaciones
automáticas: un fichero de configuración de apt propio y los temporizadores
apt-daily desactivados. El paquete unattended-upgrades y su servicio se dejan
como están (el manual los usa en dos ejercicios)."""

import unittest

from comun import su
from test_provision_entorno import Silo

FICHERO_APT = "/etc/apt/apt.conf.d/99ssoo-us-sin-actualizaciones"
AJUSTES_APT = ['APT::Periodic::Enable "0";',
               'APT::Periodic::Update-Package-Lists "0";',
               'APT::Periodic::Unattended-Upgrade "0";']
ORDEN_TEMPORIZADORES = "systemctl disable --now apt-daily.timer apt-daily-upgrade.timer"
# Solo apt-daily.service (descarga listas); apt-daily-upgrade.service, no:
# pararlo a mitad podría cortar dpkg
ORDEN_PARAR_LISTAS = "systemctl stop apt-daily.service"


def user_data(*argv, modo="normal", host="server1", ip=""):
    """El user-data que genera provision con esas opciones, como texto."""
    s = Silo(*argv)
    if modo == "nodo":
        su.calcular_ips_cluster(s.o)
    su.generar_cloudinit(s.o, "alu0000-%s" % host, host, ip, modo)
    with open(s.o.user_data, encoding="utf-8") as f:
        return f.read()


# Cada modo y cada imagen
CASOS = {
    "normal noble": lambda: user_data("server1"),
    "normal debian12": lambda: user_data("--imagen", "debian12", "server1"),
    "base glusterfs": lambda: user_data("--glusterfs", "gluster-base", modo="gluster",
                                        host="gluster-base"),
    "base glusterfs ubuntu-base": lambda: user_data("--glusterfs", "--imagen", "ubuntu-base",
                                                    "gluster-base", modo="gluster",
                                                    host="gluster-base"),
    "nodo": lambda: user_data("--gluster-cluster", modo="nodo", host="server2",
                              ip="192.168.7.11"),
    "nodo del examen con podman": lambda: user_data("--examen-glusterfs", modo="nodo",
                                                    host="server4", ip="192.168.7.13"),
}


class TestSinActualizacionesAutomaticas(unittest.TestCase):

    def test_el_fichero_de_apt_en_todas(self):
        for caso, generar in CASOS.items():
            with self.subTest(caso):
                lineas = generar().split("\n")
                self.assertEqual(lineas.count("write_files:"), 1)
                i = lineas.index("  - path: %s" % FICHERO_APT)
                self.assertEqual(lineas[i + 1:i + 5],
                                 ["    content: |"] + ["      %s" % a for a in AJUSTES_APT])

    @staticmethod
    def runcmd(texto):
        """Las órdenes de runcmd, sin el «  - »."""
        lineas = texto[texto.index("runcmd:\n"):].split("\n")[1:]
        return [l[4:] for l in lineas if l.startswith("  - ")]

    def test_los_temporizadores_lo_primero_en_todas(self):
        for caso, generar in CASOS.items():
            with self.subTest(caso):
                self.assertEqual(self.runcmd(generar())[:2],
                                 [ORDEN_TEMPORIZADORES, ORDEN_PARAR_LISTAS])

    def test_no_para_la_actualizacion_en_marcha(self):
        for caso, generar in CASOS.items():
            with self.subTest(caso):
                for orden in self.runcmd(generar()):
                    self.assertNotIn("apt-daily-upgrade.service", orden)

    def test_no_desinstala_ni_toca_el_servicio(self):
        for caso, generar in CASOS.items():
            with self.subTest(caso):
                texto = generar()
                for prohibido in ("purge", "apt-get remove", "apt remove", "systemctl mask"):
                    self.assertNotIn(prohibido, texto)
                for orden in self.runcmd(texto):
                    self.assertNotIn("unattended-upgrade", orden)

    @unittest.skipIf(su.yaml is None, "sin PyYAML")
    def test_el_yaml_se_lee_y_el_nodo_conserva_su_hosts(self):
        for caso, generar in CASOS.items():
            with self.subTest(caso):
                datos = su.yaml.safe_load(generar())
                rutas = [f["path"] for f in datos["write_files"]]
                self.assertIn(FICHERO_APT, rutas)
                fichero = datos["write_files"][rutas.index(FICHERO_APT)]
                self.assertEqual(fichero["content"].split("\n")[:3], AJUSTES_APT)
                self.assertIn(ORDEN_TEMPORIZADORES, datos["runcmd"])
                if caso.startswith("nodo"):
                    self.assertIn("/etc/hosts", rutas)

    def test_la_base_glusterfs_mantiene_el_orden_de_runcmd(self):
        texto = CASOS["base glusterfs"]()
        runcmd = texto[texto.index("runcmd:"):]
        posiciones = [runcmd.index(x) for x in (ORDEN_TEMPORIZADORES, "systemctl enable glusterd",
                                                "systemctl start qemu-guest-agent",
                                                "truncate -s 0 /etc/machine-id")]
        self.assertEqual(posiciones, sorted(posiciones))


if __name__ == "__main__":
    unittest.main()
