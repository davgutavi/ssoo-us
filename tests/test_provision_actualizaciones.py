"""Las máquinas que crea provision tienen desactivadas las actualizaciones
automáticas: un fichero de configuración de apt propio y los temporizadores
apt-daily desactivados. El paquete unattended-upgrades y su servicio se dejan
como están."""

import unittest

from comun import su
from test_provision_entorno import Silo

FICHERO_APT = "/etc/apt/apt.conf.d/99ssoo-us-sin-actualizaciones"
AJUSTES_APT = ['APT::Periodic::Enable "0";',
               'APT::Periodic::Update-Package-Lists "0";',
               'APT::Periodic::Unattended-Upgrade "0";']
ORDEN_TEMPORIZADORES = "systemctl disable --now apt-daily.timer apt-daily-upgrade.timer"
DROPIN_GLUSTERD = "/etc/systemd/system/glusterd.service.d/ssoo-us-sin-limite.conf"
AJUSTES_GLUSTERD = ["[Unit]", "StartLimitIntervalSec=0"]
CASOS_GLUSTERFS = ("base glusterfs", "base glusterfs ubuntu-base", "nodo",
                   "nodo del examen con podman")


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
                self.assertEqual(self.runcmd(generar())[0], ORDEN_TEMPORIZADORES)

    def test_ninguna_otra_orden_toca_apt_daily(self):
        # Ni los servicios (con o sin «.service»): parar apt-daily-upgrade a
        # mitad podría dejar dpkg a medias
        for caso, generar in CASOS.items():
            with self.subTest(caso):
                for orden in self.runcmd(generar())[1:]:
                    self.assertNotIn("apt-daily", orden)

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


class TestGlusterdSinLimiteDeReinicios(unittest.TestCase):
    """En la base GlusterFS y en los nodos, glusterd sin límite de reinicios: una
    actualización a mano (apt upgrade) lo reinicia en cada tanda que toca una de
    sus bibliotecas, y con el límite de la unidad de Ubuntu (6 por hora) se
    quedaría parado."""

    def test_systemd_lo_lee_en_el_primer_arranque(self):
        # Sin reinicio en frío al final (--no-wait), o con una base que ya trae
        # el paquete, nadie más recargaría systemd en este arranque
        for caso in CASOS_GLUSTERFS:
            with self.subTest(caso):
                runcmd = TestSinActualizacionesAutomaticas.runcmd(CASOS[caso]())
                self.assertEqual(runcmd[:2], [ORDEN_TEMPORIZADORES, "systemctl daemon-reload"])
        for caso in set(CASOS) - set(CASOS_GLUSTERFS):
            with self.subTest(caso):
                self.assertNotIn("daemon-reload", CASOS[caso]())

    def test_el_dropin_en_la_base_y_en_los_nodos(self):
        for caso in CASOS_GLUSTERFS:
            with self.subTest(caso):
                lineas = CASOS[caso]().split("\n")
                self.assertEqual(lineas.count("write_files:"), 1)
                i = lineas.index("  - path: %s" % DROPIN_GLUSTERD)
                self.assertEqual(lineas[i + 1:i + 4],
                                 ["    content: |"] + ["      %s" % a for a in AJUSTES_GLUSTERD])

    def test_no_en_las_maquinas_normales(self):
        for caso in set(CASOS) - set(CASOS_GLUSTERFS):
            with self.subTest(caso):
                self.assertNotIn("glusterd.service.d", CASOS[caso]())

    @unittest.skipIf(su.yaml is None, "sin PyYAML")
    def test_el_yaml_se_lee(self):
        for caso in CASOS_GLUSTERFS:
            with self.subTest(caso):
                datos = su.yaml.safe_load(CASOS[caso]())
                rutas = [f["path"] for f in datos["write_files"]]
                fichero = datos["write_files"][rutas.index(DROPIN_GLUSTERD)]
                self.assertEqual(fichero["content"], "\n".join(AJUSTES_GLUSTERD) + "\n")
                self.assertIn(FICHERO_APT, rutas)


if __name__ == "__main__":
    unittest.main()
