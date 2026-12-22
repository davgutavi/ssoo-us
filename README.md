# 🚀 ssoo-us
**Máquinas virtuales con cloud-init en los servidores de la asignatura**

**Asignatura: Sistemas Operativos, Universidad de Sevilla**

> ℹ️ `ssoo-us` sustituye a `ci-provision.sh` y `ci-diagnosis` y pasa a ser la
> herramienta del manual de laboratorio. Hace lo mismo que ellas, con las mismas
> opciones, y ya está instalado en avantasia, warcry y megadeth: no hay que
> descargar nada. Si usaba `ci-provision.sh`, cambie `./ci-provision.sh` por
> `ssoo-us provision`.

`ssoo-us` tiene tres herramientas, para tres situaciones distintas:

| ¿Qué quiere? | Orden |
|---|---|
| 🛠️ **Crear** máquinas virtuales con un solo comando (SERVER1, GlusterFS…) | `ssoo-us provision` |
| 🩺 **Revisar** una máquina que ha construido **a mano** y saber qué falla | `ssoo-us diagnosis` |
| 🔑 **Entrar**: saber por qué no puede entrar por `ssh` en una de sus máquinas | `ssoo-us acceso` |

Todas tienen su ayuda con `-h` (por ejemplo, `ssoo-us acceso -h`). Se ejecutan
con su usuario, sin `sudo`: no hace falta, y en el servidor no lo tiene.

## 📑 Índice

- [🛠️ `ssoo-us provision`: crear máquinas](#provision)
  - [Antes de empezar](#antes)
  - [Uso](#uso)
  - [Casos de uso del boletín 2](#casos)
  - [Infraestructura de los controles](#examen)
  - [Asistente con menús](#asistente)
  - [Ver y eliminar sus máquinas](#ver-eliminar)
  - [Cómo entrar en las máquinas](#entrar)
- [🩺 `ssoo-us diagnosis`: revisar una máquina hecha a mano](#diagnosis)
  - [Uso](#uso-diagnosis)
  - [Cómo leer el resultado](#resultado)
- [🔑 `ssoo-us acceso`: por qué no puede entrar en su máquina](#acceso)
- [🆘 Si algo falla](#ayuda)
- [📚 Referencia completa](#referencia)

---

<a id="provision"></a>
# 🛠️ `ssoo-us provision`: crear máquinas

Crea máquinas virtuales completas con `virt-install` y `cloud-init`, a partir
de la imagen cloud de **Ubuntu 24.04** (o de **Debian 12**, si la pide). Todas
tienen:

- usuario `administrador` con la clave pública SSH de su cuenta y `sudo` sin contraseña;
- usuario `root` con contraseña `s1st3mas`, **solo para la consola**;
- consola gráfica, `qemu-guest-agent` y zona horaria `Europe/Madrid`;
- las actualizaciones automáticas desactivadas: antes de instalar un paquete, `sudo apt
  update`; para actualizar, `sudo apt update && sudo apt upgrade`. Las máquinas creadas
  con una versión anterior de `ssoo-us` no cambian: para tenerlo, vuelva a crearlas.

<a id="antes"></a>
## 📌 Antes de empezar

Necesita lo que se monta en el manual (secciones 5.2, «Silo», y 5.3,
«Red virtual»). Si le falta alguna de estas tres cosas, `ssoo-us provision` le
ofrece crearla (le pregunta antes por cada una):

- su **silo** en `$HOME/imagenesMV`;
- su **red virtual** `SU_USUARIO-red` (compruébelo con `virsh net-list`);
- su **clave pública** en `$HOME/.ssh/id_rsa.pub`.

La imagen cloud de Ubuntu 24.04 la descarga sola la primera vez. `provision`
trabaja siempre en su silo, esté usted en el directorio que esté.

<a id="uso"></a>
## ⚙️ Uso

```bash
ssoo-us provision [opciones] MAQUINA [IP]     # una máquina (sin IP: DHCP)
ssoo-us provision [opciones] --gluster-cluster
ssoo-us provision [opciones] --examen-glusterfs
ssoo-us provision                             # asistente con menús
```

De `MAQUINA` (por ejemplo, `server1`) salen el nombre de la máquina en libvirt
(`SU_USUARIO-server1`), su nombre de host (`server1`) y su disco
(`server1.qcow2`). Al terminar, espera a que la máquina esté configurada y le
enseña su IP y cómo entrar. Esos datos quedan guardados en su silo, en
`server1-ficha.txt`: para verlos otra vez, `cat ~/imagenesMV/server1-ficha.txt`.

Las opciones más usadas:

| Opción | Qué hace |
|--------|----------|
| `--imagen debian12` | Debian 12 en lugar de Ubuntu 24.04 |
| `--extra-disks` | Seis discos extra de 40G (`vdb`..`vdg`) |
| `--ssh-pass -` | Pide una contraseña para entrar también por SSH escribiéndola |
| `--limpiar` | Si ya existe lo que se va a crear, lo elimina (le pregunta); si hay que construir una imagen base GlusterFS, cuando la nueva está lista |
| `--dry-run` | Comprueba todo y enseña lo que haría, **sin crear nada** |

Todas las demás, en la [referencia completa](docs/provision.md#funcionamiento).

<a id="casos"></a>
## 🧪 Casos de uso del boletín 2

### 🟦 Una máquina

```bash
ssoo-us provision server1                       # Ubuntu 24.04, con DHCP
ssoo-us provision server1 192.168.XXX.2         # con IP fija
ssoo-us provision --imagen debian12 server1     # Debian 12
```

`XXX` es el tercer número de su red virtual (`192.168.XXX.0/24`). Si no lo
recuerda, `ssoo-us provision --dry-run server1` le enseña la red.

### 🟩 SERVER1 (epígrafe 2.1)

```bash
ssoo-us provision --extra-disks server1 192.168.XXX.2
```

Con la IP `.2` de su red y seis discos de 40G. Lista para tomar y revertir
instantáneas en cuanto termina; `root` (contraseña `s1st3mas`) es el que le
pedirá la máquina si arranca en **modo de emergencia** (epígrafe 2.3).

### 🟥 Infraestructura GlusterFS (epígrafe 2.4)

```bash
ssoo-us provision --gluster-cluster
```

Crea la imagen base `gluster-base.qcow2` y los cuatro nodos `server1`..`server4`
(IPs `.10` a `.13`), con `glusterd` en marcha y tres discos en xfs montados en
`/gluster1`..`/gluster3`. Tarda unos tres minutos.

> ⚠️ **No borre `gluster-base.qcow2`** mientras existan los nodos: son copias suyas.

Si ya tenía máquinas con esos nombres, añada `--limpiar` para que las elimine:
lo hace cuando la imagen base nueva está lista, así que, si no llega a estarlo,
conserva lo que tenía. Más variantes en la [referencia completa](docs/provision.md#casos-de-uso).

<a id="examen"></a>
## 📝 Infraestructura de los controles de GlusterFS

```bash
ssoo-us provision --examen-glusterfs
```

> ⚠️ **Esta orden elimina** `server1`..`server4`, la imagen base y sus discos,
> si existen, con todo lo que haya hecho en ellos. Le enseña la lista y le
> pregunta; si contesta que no, no toca nada. Los elimina cuando la imagen base
> nueva está lista: si no llega a estarlo, conserva lo que tenía.

Solo si se lo pide el profesor. Deja recién creados, desde cero, la imagen base
`gluster-base.qcow2` y los cuatro nodos `server1`..`server4`:

- IP fija `.10` a `.13` de su red, 1 GB de RAM y 1 vCPU cada uno.
- **Siete discos extra** de 40G en cada nodo (`vdb`..`vdh`): `vdb`, `vdc` y `vdd`
  en xfs y montados en `/gluster1`..`/gluster3`; `vde`..`vdh`, sin formatear.
- `glusterd` habilitado (arranca con el nodo) y `/etc/hosts` con los cuatro nombres.
- **Podman** instalado en `server4` (solo en ese nodo).
- Se entra con `ssh administrador@IP` (su clave pública) y, por consola, como
  `root` (contraseña `s1st3mas`).

Tarda entre cuatro y cinco minutos. Los deja **apagados**, cada uno con la instantánea
`estado_inicial`. Para arrancarlos (con su usuario en lugar de `SU_USUARIO`):

```bash
for n in server1 server2 server3 server4; do virsh start SU_USUARIO-$n; done
```

Para volver a dejarlos como recién creados, sin construirlos de nuevo (se pierde lo
que haya hecho en ellos), revierta la instantánea (los que estén encendidos se
apagan) y arránquelos después:

```bash
for n in server1 server2 server3 server4; do virsh snapshot-revert SU_USUARIO-$n estado_inicial; done
```

El resumen del final le da estas órdenes con sus nombres, y quedan también en la
ficha de cada nodo (`~/imagenesMV/server1-ficha.txt`...).

Detalles, opciones y qué hacer si falla, en la
[referencia completa](docs/provision.md#caso-examen).

<a id="asistente"></a>
## 🧭 Asistente con menús

```bash
ssoo-us provision
```

Sin argumentos se abre un asistente que le guía por los casos del boletín: usted elige qué
hacer, el nombre, la red (DHCP o una IP fija, de la que le propone la primera
libre) y las opciones, y antes de ejecutar le enseña **el comando equivalente**.
Se maneja con el teclado o con el **ratón**:

| Tecla | Qué hace |
|-------|----------|
| `↑` `↓` | Moverse |
| `Espacio` (o un clic) | Marcar una opción |
| `Intro` | Seguir |
| `Tab` | Pasar a los botones «Atrás» y «Siguiente» |
| `Esc` | Volver atrás sin perder lo escrito |
| `Ctrl+C` | Salir |

<a id="ver-eliminar"></a>
## 🗂️ Ver y eliminar sus máquinas

```bash
ssoo-us provision --listar                     # sus máquinas, su estado, su IP y sus discos
ssoo-us provision --eliminar server1           # una máquina, con sus discos y su ficha
ssoo-us provision --eliminar server1 server2 server3 server4 gluster-base   # el clúster entero
ssoo-us provision --eliminar-todo              # todas, y los discos sin máquina (lo pregunta aparte)
```

Siempre le enseña lo que va a eliminar y le pide confirmación. Nunca borra un
disco que use otra máquina ni las imágenes cloud.

> ⚠️ `--eliminar-todo` le pregunta **aparte** por los discos del silo que no usa
> ninguna máquina (por ejemplo, uno que haya creado usted). Con `--si` no pregunta
> nada: **los borra también**.

<a id="entrar"></a>
## 🔐 Cómo entrar en las máquinas

```bash
ssh administrador@192.168.XXX.Y          # con su clave
virsh console SU_USUARIO-server1         # consola: root / s1st3mas (salga con Ctrl+])
```

> 💡 Si `ssh` avisa de `REMOTE HOST IDENTIFICATION HAS CHANGED`, esa IP la tuvo
> antes otra máquina suya: `provision` le da al terminar la orden `ssh-keygen -R`
> que lo resuelve.

---

<a id="diagnosis"></a>
# 🩺 `ssoo-us diagnosis`: revisar una máquina hecha a mano

Si construye una máquina **a mano**, siguiendo el manual (sección 5.4), y algo
no funciona, `diagnosis` revisa su trabajo y le dice **qué falla, por qué, cómo
arreglarlo y en qué sección del manual se explica**. No hace falta para las
máquinas creadas con `provision`.

**Solo lee:** no cambia ningún archivo, no arranca ni apaga máquinas y no
muestra nunca su clave privada.

<a id="uso-diagnosis"></a>
## ▶️ Uso

Desde cualquier directorio:

```bash
ssoo-us diagnosis server1
```

Si está en un silo, o en un directorio con archivos de cloud-init, revisa ese
directorio; si no (por ejemplo, desde su directorio personal), su silo
(`$HOME/imagenesMV` o el que tenga), y se lo dice, con el `cd` que hay que
hacer antes de copiar sus soluciones. Si no tiene silo, también se lo dice.

- **Si la máquina aún no existe**, revisa lo que necesita `virt-install`: su
  silo, su red, la imagen y el disco, `user-data`, `meta-data` y
  `network-config`, sus claves y, si ya lo intentó, qué dijo `virt-install`.
- **Si ya existe y no puede entrar**, revisa la máquina, su red, su disco, sus
  claves, la orden con la que la creó y sus archivos. Si está encendida, le
  pedirá que la apague (`virsh shutdown`) para poder leer su disco.

<a id="resultado"></a>
## 📋 Cómo leer el resultado

| | |
|---|---|
| `OK` | Está bien. |
| `AVISO` | Se aparta del manual o puede dar problemas, pero no impide seguir. |
| `ERROR` | Está mal: hay que arreglarlo. |
| `--` | No se ha podido comprobar, porque falla algo de lo que depende. |

Cada AVISO y cada ERROR dice qué efecto tiene, **cómo arreglarlo** (con las
órdenes listas para copiar) y la sección del manual.

> 💡 Empiece siempre por el **primer ERROR**: los demás pueden ser consecuencia suya.

```
ARCHIVOS DE CLOUD-INIT
  OK     Existe user-data
  ERROR  user-data tiene comillas curvas (línea 4) [B1]
         Caracteres: U+2018, U+2019; la comilla es «'».
         Cómo arreglarlo: suele pasar al copiar del PDF o de la web. Escriba
         esa parte a mano con nano.
         Manual: sección 5.4.1 (Pasos preliminares)
```

Si le dice «avise al profesor», el problema no es suyo: comuníqueselo tal cual
(ver [Si algo falla](#ayuda)).

---

<a id="acceso"></a>
# 🔑 `ssoo-us acceso`: por qué no puede entrar en su máquina

Si `ssh administrador@IP` no le deja entrar en una de sus máquinas (la haya
creado a mano, con `ssoo-us provision` o con `ci-provision.sh`), `acceso` le
dice por qué y cómo arreglarlo, **sin apagarla**:

```bash
ssoo-us acceso control2
ssoo-us acceso server1 --ip 192.168.XXX.2    # si no encuentra sola su IP
```

La máquina se indica como la llama usted (`control2`, `server1`) o con su usuario
delante (`SU_USUARIO-server1`). `ssoo-us acceso -h` da todas las opciones.

Con la máquina encendida, mira por orden:

1. **La máquina y su red:** si está encendida (y, si está apagada, si le falta
   algún disco para arrancar), su IP, si responde y si el puerto 22 está abierto.
   La IP fija de una máquina de `ssoo-us provision` la encuentra también en modo
   de emergencia.
2. **Lo que dice `ssh`** al entrar con su clave, y qué significa:
   `REMOTE HOST IDENTIFICATION HAS CHANGED`, la clave privada con permisos
   demasiado abiertos, o `Permission denied (publickey)`.
3. **Qué clave tiene la máquina**, comparada con las suyas. Si cambió su
   clave después de crear la máquina, se lo dice y le explica cómo añadirle la
   nueva, con la orden exacta para hacerlo desde su consola como `root`. Si la
   hizo a mano, `root` no tiene contraseña y antes hay que dársela
   (procedimiento R de la FAQ del manual). Si la máquina tiene una clave suya
   antigua que conserva, le dice cómo entrar con ella.

Se lee igual que `diagnosis` (`OK`, `AVISO`, `ERROR`, con «Cómo arreglarlo» y
la sección del manual) y
**solo lee**: no cambia nada en la máquina ni en su cuenta. Para ver la clave
sin apagarla usa el agente QEMU de la máquina, que tienen las creadas con
`ssoo-us provision` y con `ci-provision.sh`; si no lo tiene, le dice cómo
revisarla con `ssoo-us diagnosis`. Sus códigos de salida son los de
[`diagnosis`](docs/diagnosis.md#resultado): 0 si no hay ningún `ERROR`, 1 si hay
alguno y 2 si no se ha podido hacer la revisión.

No es lo mismo que `ssoo-us diagnosis --acceso`: `acceso` mira la máquina
encendida, sin apagarla, y `diagnosis --acceso` revisa además su disco, la orden
de `virt-install` y sus archivos de cloud-init; para leer el disco, le pide que
la apague.

---

<a id="ayuda"></a>
# 🆘 Si algo falla

Si una orden termina con un error que no entiende, o le dice que avise al
profesor, pregunte en el chat de dudas de la asignatura y envíe:

1. La versión: `ssoo-us --version` (lo que trae cada una está en
   [CHANGELOG.md](CHANGELOG.md)).
2. La orden que ha usado, tal cual (sin su contraseña, si la escribió).
3. Lo que ha salido en pantalla, copiado como texto. Si usó `--ssh-pass`,
   borre antes la contraseña: el resumen final la muestra.
4. Con `provision`, las últimas líneas de su registro, que se ven con
   `tail -n 40 ~/.cache/ssoo-us/provision.log` (cada línea lleva la fecha y la
   hora). El registro guarda lo que ha hecho cada ejecución: la orden (sin la
   contraseña de `--ssh-pass`), las máquinas, discos, imágenes y carpetas que ha
   creado o eliminado, cómo terminó (con el mensaje de error, si lo hubo) y, si
   ha fallado la herramienta, el detalle del fallo. Está en su cuenta, solo lo
   puede leer usted, y cuando pasa de 1 MB se guarda como `provision.log.1` (que
   sustituye al anterior) y se empieza otro.
5. Con `diagnosis` o `acceso`, si le dice que ha fallado la herramienta: repita
   la orden añadiendo `--depurar` y envíe también lo que salga.

---

<a id="referencia"></a>
# 📚 Referencia completa

- [🛠️ `ssoo-us provision`](docs/provision.md): todas las opciones, el asistente,
  `--limpiar`, los casos de uso con sus variantes, los accesos, los archivos que
  crea, los códigos de error y las opciones avanzadas.
- [🩺 `ssoo-us diagnosis`](docs/diagnosis.md): qué revisa en cada caso, lo que no
  revisa y sus códigos de salida.

---

**David Gutiérrez Avilés** · Profesor Titular de Universidad · Departamento de
Lenguajes y Sistemas Informáticos · Universidad de Sevilla

<sub>[Para el profesorado](PROFESORADO.md) · [Desarrollo](DESARROLLO.md) · [Licencia MIT](LICENSE)</sub>
