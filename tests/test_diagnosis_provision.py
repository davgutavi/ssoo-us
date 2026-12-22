"""diagnosis revisa las máquinas que ha creado ssoo-us provision (las sueltas y
los nodos del clúster) contra lo que crea provision, no contra el manual, y
nunca aconseja eliminarlas con su disco."""

import os
import subprocess
import tempfile
import unittest

import falso_libvirt as fl
from comun_diagnosis import META_DATA, NETWORK_CONFIG, USER_DATA, Claves, cd, escribir, necesita_yaml
import test_diagnosis_salida as salida
from test_diagnosis_acceso import ESTADO, LINEA, MANUAL, disco_bueno

RECHAZA = (255, "", "Permission denied (publickey).\n")
FICHA = ("Ficha del nodo alu0000-server2 de la infraestructura GlusterFS (la escribe ssoo-us "
         "provision)\nCreada el 15-12-2026 a las 10:00 con:\n  ssoo-us provision "
         "--gluster-cluster --discos-nodo 3\nSi su IP es por DHCP...\n")
FICHA_EXAMEN = FICHA.replace("--gluster-cluster --discos-nodo 3", "--si --examen-glusterfs")
FICHA_SUELTA = ("Ficha de la máquina alu0000-server2 (la escribe ssoo-us provision)\n"
                "Creada el 15-12-2026 a las 10:00 con:\n  ssoo-us provision --si server2 "
                "192.168.7.2\n")
# Lo que añade provision al user-data de un nodo: sus discos en xfs
DE_NODO = "fs_setup:\n  - device: /dev/vdb\n    filesystem: xfs\n"


def qemu_img(*args):
    subprocess.run(["qemu-img", "create", "-q"] + list(args), check=True)


class TestMaquinaDeProvision(unittest.TestCase):

    preparar_alumno = salida.TestOpciones.preparar_alumno
    ejecutar_en = salida.TestOpciones.ejecutar_en
    ejecutar_main = salida.TestOpciones.ejecutar_main

    def nodo(self, home, nombre="server2", activo=True, ficheros=True,
             respaldo="gluster-base.qcow2", ficha=None, es_nodo=True, a_mano_despues=False,
             ip_fija=True, extras=(), sin_privada=False):
        """Un nodo del clúster como lo deja provision: su disco es copia de
        gluster-base.qcow2 (copia, a su vez, de la imagen noble), con 1024 MiB
        y 1 vCPU, sus ficheros en cloudinit-alu0000-NODO/ y ninguno suelto en
        el silo."""
        silo, conn = self.preparar_alumno(home)
        for f in ("user-data", "meta-data", "network-config"):
            os.remove(os.path.join(silo, f))
        base = os.path.join(silo, "gluster-base.qcow2")
        qemu_img(base, "-f", "qcow2", "-b", cd.IMAGEN_NOBLE, "-F", "qcow2", "40G")
        disco = os.path.join(silo, "%s.qcow2" % nombre)
        if respaldo:
            qemu_img(disco, "-u", "-f", "qcow2", "-b", respaldo, "-F", "qcow2", "40G")
        else:   # Un disco que no es qcow2: hay que rehacer la máquina
            qemu_img(disco, "-f", "raw", "1G")
        os.chmod(disco, 0o644)
        if ficheros:
            carpeta = os.path.join(silo, "cloudinit-alu0000-%s" % nombre)
            os.mkdir(carpeta, 0o700)
            escribir(os.path.join(carpeta, "cip-user.yaml"),
                     USER_DATA.format(clave=Claves.publica("sin_frase"))
                     + (DE_NODO if es_nodo else ""))
            # El instance-id de provision lleva la fecha y la hora de la orden
            escribir(os.path.join(carpeta, "cip-meta.yaml"),
                     META_DATA.replace("server1", nombre).replace(
                         "instance-id: alu0000-%s" % nombre,
                         "instance-id: alu0000-%s-20261215100000" % nombre))
            if ip_fija:
                escribir(os.path.join(carpeta, "cip-net.yaml"), NETWORK_CONFIG)
            # Lo que provision deja en el registro de virt-install
            escribir(os.path.join(home, ".cache", "virt-manager", "virt-install.log"), LINEA % (
                "--quiet --name alu0000-%s --ram 1024 --vcpus 1 --import --disk path=%s,"
                "format=qcow2,bus=virtio --os-variant ubuntu24.04 --network network=alu0000-red "
                "--cloud-init user-data=%s/cip-user.yaml,meta-data=%s/cip-meta.yaml,"
                "network-config=%s/cip-net.yaml --graphics spice --noautoconsole"
                % (nombre, disco, carpeta, carpeta, carpeta))
                + (LINEA % MANUAL.replace("server1", nombre) if a_mano_despues else ""))
        if ficha:
            escribir(os.path.join(silo, "%s-ficha.txt" % nombre), ficha)
        if sin_privada:
            os.remove(os.path.join(home, ".ssh", "id_rsa"))
        conn.dominios.append(fl.Dominio("alu0000-%s" % nombre,
                                        [disco] + [os.path.join(silo, e) for e in extras],
                                        activo=activo,
                                        red="alu0000-red", memoria_kib=1048576, vcpus=1))
        return silo, conn

    def revisar(self, argv=("server2",), desde_otro=False, disco=None, **kw):
        """desde_otro: desde ~/practica, con los archivos del manual (no el silo)."""
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            os.makedirs(os.path.join(home, ".cache", "virt-manager"))
            silo, conn = self.nodo(home, **kw)
            donde = silo
            if desde_otro:
                donde = os.path.join(home, "practica")
                os.mkdir(donde)
                escribir(os.path.join(donde, "user-data"),
                         USER_DATA.format(clave=Claves.publica("sin_frase")))
                escribir(os.path.join(donde, "meta-data"), META_DATA.replace("server1", "server2"))
                escribir(os.path.join(donde, "network-config"), NETWORK_CONFIG)
            if callable(disco):
                disco = disco(silo)
            return self.ejecutar_en(home, donde, conn, list(argv), puerto="abierto",
                                    ping=True, ssh=RECHAZA, disco=disco)

    @staticmethod
    def disco_de(silo, netplan=None, **cambios_de_la_prueba):
        """Lo que guestfish lee en el disco de un nodo de provision: dos instancias
        (la de la base y la suya) y el user-data de su carpeta."""
        carpeta = os.path.join(silo, "cloudinit-alu0000-server2")
        with open(os.path.join(carpeta, "cip-user.yaml"), encoding="utf-8") as f:
            cambios = {"/var/lib/cloud/instance/user-data.txt": f.read(),
                       "/var/lib/cloud/data/status.json": ESTADO}
        if netplan is not None:
            cambios["/etc/netplan/50-cloud-init.yaml"] = netplan
        cambios.update(cambios_de_la_prueba)
        return (disco_bueno(**cambios),
                ["alu0000-gluster-base-20261215095000", "alu0000-server2-20261215100000"], None)

    @necesita_yaml
    def test_apagado_sus_dos_instance_id_no_son_un_fallo(self):
        _, salida, _ = self.revisar(activo=False, disco=self.disco_de)
        self.assertNotIn("instance-id distintos", salida)
        self.assertNotIn("[D2]", salida)

    def revisar_clave(self, authorized_keys, user_data=None, **kw):
        """La revisión de una máquina apagada con ese authorized_keys en su disco."""
        cambios = {"/home/administrador/.ssh/authorized_keys": authorized_keys}
        if user_data is not None:
            cambios["/var/lib/cloud/instance/user-data.txt"] = user_data
        _, salida, _ = self.revisar(activo=False, ficha=FICHA_SUELTA, es_nodo=False,
                                    disco=lambda silo: self.disco_de(silo, **cambios), **kw)
        return " ".join(salida.split())

    def comprobar_que_anade_la_clave(self, salida):
        self.assertIn("No hace falta volver a crear la máquina", salida)
        self.assertIn("virsh start alu0000-server2", salida)
        self.assertIn("virsh console alu0000-server2", salida)
        self.assertIn(">> /home/administrador/.ssh/authorized_keys", salida)
        self.assertNotIn("--limpiar", salida)
        self.assertNotIn("no ha vuelto a aplicar", salida)
        self.assertLess(salida.index("virsh start alu0000-server2"),
                        salida.index("virsh console alu0000-server2"))

    @necesita_yaml
    def test_sin_ninguna_clave_se_anade_sin_volver_a_crearla(self):
        salida = self.revisar_clave("")
        self.comprobar_que_anade_la_clave(salida)
        self.assertIn("En la máquina: ninguna clave", salida)

    @necesita_yaml
    def test_con_otra_clave_se_anade_sin_volver_a_crearla(self):
        # La que lleva el user-data es la de ahora: alguien ha cambiado authorized_keys
        salida = self.revisar_clave(Claves.publica("portatil") + "\n")
        self.comprobar_que_anade_la_clave(salida)
        self.assertIn("alu0000@portatil", salida)

    @necesita_yaml
    def test_clave_regenerada_se_anade_sin_volver_a_crearla(self):
        # La máquina y los archivos de provision llevan la anterior
        portatil = Claves.publica("portatil")

        def disco(silo):
            user_data = USER_DATA.format(clave=portatil)
            escribir(os.path.join(silo, "cloudinit-alu0000-server2", "cip-user.yaml"), user_data)
            return self.disco_de(silo, **{
                "/home/administrador/.ssh/authorized_keys": portatil + "\n"})
        _, salida, _ = self.revisar(activo=False, ficha=FICHA_SUELTA, es_nodo=False, disco=disco)
        salida = " ".join(salida.split())
        self.comprobar_que_anade_la_clave(salida)
        self.assertEqual(salida.count("[B5]"), 1)         # y no se dice dos veces

    @necesita_yaml
    def test_sin_authorized_keys_se_anade_sin_volver_a_crearla(self):
        salida = self.revisar_clave(None)
        self.comprobar_que_anade_la_clave(salida)
        self.assertLess(salida.index("mkdir -p /home/administrador/.ssh"),
                        salida.index(">> /home/administrador/.ssh/authorized_keys"))
        # Con /home en otro disco (boletín 2) puede estar bien: aquí no se ve
        self.assertIn("Si /home está en otro disco", salida)
        self.assertLess(salida.index("Si /home está en otro disco"),
                        salida.index("virsh start alu0000-server2"))

    @necesita_yaml
    def test_si_cloud_init_fallo_hay_que_volver_a_crearla(self):
        # Añadir la clave no arregla lo demás: un solo consejo en el informe
        resultado = '{"v1": {"errors": ["fallo"], "recoverable_errors": {}}}'
        for claves in (None, "", Claves.publica("portatil") + "\n"):
            def disco(silo):
                return self.disco_de(silo, **{
                    "/home/administrador/.ssh/authorized_keys": claves,
                    "/var/lib/cloud/data/result.json": resultado})
            _, salida, _ = self.revisar(activo=False, ficha=FICHA_SUELTA, es_nodo=False,
                                        disco=disco)
            salida = " ".join(salida.split())
            self.assertIn("cloud-init terminó con errores", salida)
            self.assertIn("[B5]", salida)
            self.assertIn("--limpiar", salida)
            self.assertNotIn("No hace falta volver a crear la máquina", salida)

    @necesita_yaml
    def test_falta_el_disco_principal_dice_que_se_puede_devolver(self):
        def disco(silo):
            os.rename(os.path.join(silo, "server2.qcow2"), os.path.join(silo, "otro.qcow2"))
            return self.disco_de(silo)
        codigo, salida, _ = self.revisar(activo=False, ficha=FICHA_SUELTA, es_nodo=False,
                                         disco=disco)
        salida = " ".join(salida.split())
        self.assertEqual(codigo, 1)
        self.assertIn("No existe el disco de la máquina", salida)
        self.assertLess(salida.index("devuélvalo a su sitio"), salida.index("--limpiar"))

    @necesita_yaml
    def test_la_contrasena_de_root_segun_su_user_data(self):
        con_root = (USER_DATA.format(clave=Claves.publica("sin_frase"))
                    + "chpasswd:\n  users:\n    - name: root\n      password: %s\n"
                    % cd.PASS_CONSOLA)
        salida = self.revisar_clave("", con_root)
        self.assertIn("la contraseña es %s" % cd.PASS_CONSOLA, salida)
        self.assertNotIn("procedimiento R", salida)
        # Creada con --no-root: antes de arrancarla hay que dársela
        salida = self.revisar_clave("")
        self.assertIn("procedimiento R", salida)
        self.assertLess(salida.index("procedimiento R"),
                        salida.index("virsh start alu0000-server2"))

    @necesita_yaml
    def test_falta_un_disco_extra(self):
        for activo in (False, True):
            codigo, salida, _ = self.revisar(
                activo=activo, disco=self.disco_de, ficha=FICHA_SUELTA, es_nodo=False,
                extras=("server2-vdb.qcow2", "gluster-base.qcow2"))
            salida = " ".join(salida.split())
            self.assertEqual(codigo, 1)
            self.assertIn("Falta un disco de la máquina: server2-vdb.qcow2", salida)
            self.assertIn("virsh detach-disk alu0000-server2 vdb --config", salida)
            self.assertNotIn("alu0000-server2 vdc", salida)      # ese existe
            self.assertNotIn("--limpiar", salida)
            if activo:
                # QEMU lo tiene abierto: los datos se pierden al apagarla
                self.assertIn("No la apague todavía", salida)
                self.assertNotIn("no se puede recuperar", salida)
                self.assertNotIn("para revisarlo, apáguela", salida)
                self.assertLess(salida.index("Copie antes"), salida.index("detach-disk"))
            else:
                self.assertNotIn("No la apague", salida)

    @necesita_yaml
    def test_falta_el_disco_principal_de_una_encendida(self):
        def disco(silo):
            os.remove(os.path.join(silo, "server2.qcow2"))
            return self.disco_de(silo)
        _, salida, _ = self.revisar(activo=True, ficha=FICHA_SUELTA, es_nodo=False, disco=disco)
        salida = " ".join(salida.split())
        self.assertLess(salida.index("No la apague todavía"), salida.index("--limpiar"))

    @necesita_yaml
    def test_sin_la_clave_privada_antes_hay_que_generar_otra_pareja(self):
        # La pública que queda no sirve: ni se añade ni se pide volver a crearla
        salida = self.revisar_clave("", sin_privada=True)
        self.assertIn("No existe ~/.ssh/id_rsa", salida)
        self.assertIn("No hace falta volver a crear la máquina", salida)
        self.assertNotIn(">> /home/administrador/.ssh/authorized_keys", salida)
        self.assertNotIn("vuelva a crear las máquinas", salida)
        self.assertIn("ssh-keygen -t rsa", salida)

    @necesita_yaml
    def test_con_todos_los_discos_no_falta_ninguno(self):
        _, salida, _ = self.revisar(activo=False, disco=self.disco_de,
                                    extras=("gluster-base.qcow2",))
        self.assertNotIn("Falta", salida)

    @necesita_yaml
    def test_con_ip_por_dhcp(self):
        # Encendida y sin la IP en las tablas ARP: el motivo no es un meta-data ajeno
        _, salida, _ = self.revisar(ip_fija=False, ficha=FICHA_SUELTA, es_nodo=False)
        self.assertNotIn("es de otra máquina", salida)
        self.assertIn("sin IP fija", " ".join(salida.split()))
        # Apagada: la red de su disco es la de DHCP, y no es un fallo
        dhcp = "network:\n  version: 2\n  ethernets:\n    enp1s0:\n      dhcp4: true\n"
        _, salida, _ = self.revisar(activo=False, ip_fija=False, ficha=FICHA_SUELTA,
                                    es_nodo=False,
                                    disco=lambda silo: self.disco_de(silo, dhcp))
        self.assertNotIn("no tiene addresses", salida)
        self.assertIn("toma su IP por DHCP", " ".join(salida.split()))

    @necesita_yaml
    def test_no_aconseja_la_orden_con_si(self):
        # --limpiar elimina los cuatro nodos: se tiene que poder confirmar antes
        _, salida, _ = self.revisar(respaldo=None, ficha=FICHA_EXAMEN)
        self.assertIn("ssoo-us provision --limpiar --examen-glusterfs", salida)
        self.assertNotIn("--si", salida)
        _, salida, _ = self.revisar(respaldo=None, ficha=FICHA_SUELTA, es_nodo=False)
        self.assertIn("ssoo-us provision --limpiar server2 192.168.7.2", salida)
        self.assertNotIn("--si", salida)

    @necesita_yaml
    def test_si_despues_la_creo_a_mano_se_revisa_como_del_manual(self):
        # La carpeta sobrevive a virsh undefine; la última orden es la del manual
        _, salida, _ = self.revisar(a_mano_despues=True)
        self.assertNotIn("creada con ssoo-us provision", salida)
        self.assertIn("No existe el archivo user-data", salida)

    @necesita_yaml
    def test_sin_ficha_un_nodo_se_reconoce_por_su_cloud_init(self):
        _, salida, _ = self.revisar(respaldo=None)
        self.assertIn("los cuatro nodos", " ".join(salida.split()))
        _, salida, _ = self.revisar(respaldo=None, es_nodo=False)
        self.assertNotIn("--gluster-cluster", salida)
        self.assertNotIn("los cuatro nodos", " ".join(salida.split()))

    @necesita_yaml
    def test_antes_desde_otro_directorio_tampoco_aconseja_eliminarla(self):
        _, salida, _ = self.revisar(argv=("server2", "--antes"), desde_otro=True, ficha=FICHA)
        self.assertIn("Ya existe la máquina alu0000-server2", salida)
        self.assertNotIn("--remove-all-storage", salida)
        self.assertIn("--limpiar --gluster-cluster", salida)

    @necesita_yaml
    def test_un_nodo_no_da_los_fallos_del_manual(self):
        codigo, salida, _ = self.revisar()
        self.assertIn("ssoo-us provision", salida)
        self.assertNotIn("no es como el del manual", salida)
        self.assertNotIn("No existe user-data", salida)
        self.assertNotIn("No existe meta-data", salida)
        self.assertNotIn("el manual pide 2048", salida)
        self.assertNotIn("el manual pide 2", salida)
        self.assertNotIn("el manual, 2048", salida)
        self.assertNotIn("el manual, 2", salida)
        self.assertIn("Máquina creada con ssoo-us provision: se revisa como tal", salida)
        self.assertIn("server2.qcow2: qcow2, copia COW de gluster-base.qcow2", salida)
        self.assertIn("user-data: cloudinit-alu0000-server2/cip-user.yaml", salida)
        # El fallo real sigue saliendo
        self.assertIn("rechaza su clave", salida)
        self.assertEqual(codigo, 1)

    @necesita_yaml
    def test_nunca_aconseja_eliminarla_con_su_disco(self):
        _, salida, _ = self.revisar()
        self.assertNotIn("--remove-all-storage", salida)
        _, salida, _ = self.revisar(respaldo=None)
        self.assertIn("El disco server2.qcow2 no es qcow2", salida)
        self.assertNotIn("--remove-all-storage", salida)
        self.assertIn("--limpiar", salida)

    @necesita_yaml
    def test_con_su_ficha_da_su_orden_con_limpiar(self):
        _, salida, _ = self.revisar(respaldo=None, ficha=FICHA)
        self.assertIn("ssoo-us provision --limpiar --gluster-cluster --discos-nodo 3", salida)
        self.assertIn("los cuatro nodos", " ".join(salida.split()))
        self.assertNotIn("--remove-all-storage", salida)

    @necesita_yaml
    def test_antes_de_crearla_tampoco_aconseja_eliminarla_con_su_disco(self):
        _, salida, _ = self.revisar(argv=("server2", "--antes"), ficha=FICHA)
        self.assertIn("Ya existe la máquina alu0000-server2", salida)
        self.assertNotIn("--remove-all-storage", salida)
        self.assertNotIn("rm server2.qcow2", salida)
        self.assertIn("--limpiar --gluster-cluster", salida)

    @necesita_yaml
    def test_la_ip_sale_de_sus_ficheros(self):
        _, salida, _ = self.revisar()
        self.assertIn("IP 192.168.7.2 (de cloudinit-alu0000-server2/cip-net.yaml)", salida)

    @necesita_yaml
    def test_sin_su_carpeta_se_revisa_como_del_manual(self):
        _, salida, _ = self.revisar(ficheros=False)
        self.assertNotIn("creada con ssoo-us provision", salida)
        self.assertIn("el manual pide 2048", salida)


class TestPasosRehacer(unittest.TestCase):

    def tearDown(self):
        cd.CONTEXTO.clear()

    def test_avisa_de_lo_que_se_pierde(self):
        for tipo in ("suelta", "cluster"):
            cd.CONTEXTO.update(uvus="alu0000", maquina="server1", de_provision=tipo)
            pasos = " ".join(cd.pasos_rehacer())
            self.assertIn("se pierde lo que haya en sus discos, con sus instantáneas", pasos, tipo)

    def test_de_una_maquina_del_manual(self):
        cd.CONTEXTO.update(uvus="alu0000", maquina="server1")
        self.assertIn("$ virsh undefine alu0000-server1 --remove-all-storage",
                      cd.pasos_rehacer())

    def test_de_una_maquina_suelta_de_provision(self):
        cd.CONTEXTO.update(uvus="alu0000", maquina="web", de_provision="suelta")
        pasos = "\n".join(cd.pasos_rehacer("Corrija algo."))
        self.assertNotIn("--remove-all-storage", pasos)
        # Lo que habría que corregir es del manual: provision genera todo de nuevo
        self.assertNotIn("Corrija algo.", pasos)
        self.assertIn("ssoo-us provision", pasos)
        self.assertIn("--limpiar", pasos)

    def test_de_un_nodo_del_cluster(self):
        cd.CONTEXTO.update(uvus="alu0000", maquina="server3", de_provision="cluster")
        pasos = "\n".join(cd.pasos_rehacer())
        self.assertNotIn("--remove-all-storage", pasos)
        self.assertIn("--gluster-cluster", pasos)
        self.assertIn("los cuatro nodos", pasos)


if __name__ == "__main__":
    unittest.main()
