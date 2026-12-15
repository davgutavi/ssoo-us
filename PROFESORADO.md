# 👨‍🏫 ssoo-us — Para el profesorado

Esta página es para el profesorado de la asignatura. Si es alumno, lo que
necesita está en el [README](README.md).

Para revisar la cuenta de un alumno como si la revisara él (`ssoo-us-admin`),
consulta la documentación del profesorado de los servidores.

---

# 1. 📝 Infraestructura de los controles de GlusterFS

La orden para el anuncio del control:

```bash
ssoo-us provision --examen-glusterfs
```

Construye de cero los cuatro nodos, con siete discos extra cada uno (`vdb`..`vdh`;
solo los tres primeros, formateados y montados), y Podman instalado en `server4`.
Crea lo mismo que `ssoo-us provision --limpiar --gluster-cluster --discos-nodo 7`
(que sigue funcionando igual) más Podman en `server4`, y deja los nodos
**apagados**, cada uno con la instantánea `estado_inicial`: el alumno los arranca
con `virsh start` y puede volver a ella en lugar de reconstruirlos. Detalles y opciones que admite, en
[la referencia](docs/provision.md#caso-examen). `ci-provision.sh` no tiene esta
opción.

---

# 2. 📦 Instalar o actualizar `ssoo-us` en un servidor

`ssoo-us` está instalado en cada servidor como una orden para todos los
usuarios, así que todos usan la misma versión (lo que trae cada una, en
[CHANGELOG.md](CHANGELOG.md)). Se ejecuta con los permisos de
quien la lanza. Necesita:

| Qué | Paquete | Para qué |
|-----|---------|----------|
| `/usr/bin/python3` (3.8 o posterior) | `python3` | todo |
| PyYAML | `python3-yaml` | `diagnosis` (estructura de los archivos de cloud-init) |
| `libvirt` de Python | `python3-libvirt` | `diagnosis` y `acceso` |
| `prompt_toolkit` | `python3-prompt-toolkit` | el asistente (`ssoo-us provision --menu`) |
| `virsh`, `virt-install` | `libvirt-clients`, `virtinst` | `provision` (y `virsh`, `diagnosis` y `acceso`) |
| `qemu-img` | `qemu-utils` | `provision` y `diagnosis` |
| `wget` o `curl` | `wget`, `curl` | `provision` (descarga de la imagen cloud) |
| `ssh`, `ssh-keygen`, `ssh-add` | `openssh-client` | la clave SSH (`provision`), `diagnosis` y `acceso` |
| `ping`, `ip` | `iputils-ping`, `iproute2` | `provision` y `diagnosis` |
| `guestfish` | `libguestfs-tools` | `diagnosis` (lee el disco de una máquina apagada) |

Con la cuenta de un profesor, en el servidor, se crea una carpeta solo suya
(`DIR`, la ruta que imprime la orden):

```bash
DIR=$(mktemp -d) && mkdir -m 700 "$DIR/tools" && echo "$DIR"
```

Se copian a ella `ssoo-us` (en `DIR/`) y `tools/instalar.sh` (en `DIR/tools/`) y
se ejecuta:

```bash
sudo bash DIR/tools/instalar.sh            # instala o actualiza
sudo bash DIR/tools/instalar.sh --quitar   # lo quita
```

El instalador no instala nada si `ssoo-us`, `instalar.sh` o sus carpetas no son
de quien lanza `sudo` o de root, si otros usuarios pueden modificarlos o si son
enlaces simbólicos: dice cuál y cómo arreglarlo.

Instala `/usr/local/bin/ssoo-us`:

- Antes comprueba que el `python3` del sistema puede con él, y avisa si le falta
  alguno de los módulos de la tabla.
- Dice qué versión había y cuál queda.
- Lo copia con otro nombre y luego lo renombra: quien lo esté usando en ese
  momento sigue con la versión anterior y nadie ve un archivo a medias.

**Cada instalación lleva su versión** (`ssoo-us --version`). El instalador no
instala un `ssoo-us` distinto con la misma versión que el que ya está: antes hay
que subirla (ver [DESARROLLO.md](DESARROLLO.md)). Si es exactamente el mismo,
dice que no hay nada que hacer.

---

[README](README.md) · [Desarrollo](DESARROLLO.md)
