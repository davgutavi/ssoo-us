# 🛠️ ssoo-us provision: referencia completa

Todo sobre `ssoo-us provision`. Para empezar basta con el [README](../README.md).

## Índice

1. [Requisitos previos](#requisitos)
2. [Funcionamiento](#funcionamiento): parámetros, opciones, asistente, `--limpiar`, ver y eliminar
3. [Casos de uso](#casos-de-uso)
4. [Accesos configurados](#accesos) y [actualizaciones](#actualizaciones)
5. [Archivos generados](#archivos)
6. [Códigos de error](#codigos)
7. [Opciones avanzadas](#opciones-avanzadas)

---

# 📘 Notas sobre los ejemplos

- **SU_USUARIO** = su usuario en el servidor  
- **192.168.XXX.Y** = una IP de su red virtual privada (`XXX` es el tercer número de su red)  
- **soserver** = avantasia / warcry / megadeth  

---

<a id="requisitos"></a>
# 1. 📌 Requisitos previos

## **1. Tener el silo creado**
Debe estar configurado en la ruta:

```
$HOME/imagenesMV/
```

Si no lo tiene, `ssoo-us provision` le ofrece crearlo antes de empezar, como en
la sección 5.2 del manual («Silo»): el directorio y, en libvirt, el silo
`SU_USUARIO-imagenesMV` que apunta a él (activo y con arranque automático).

## **2. Tener una red virtual creada**
Con el nombre `SU_USUARIO-red`. Compruébelo con:

```bash
virsh net-list
```

Si no tiene ninguna, `ssoo-us provision` le ofrece crearla antes de empezar,
como en la sección 5.3 del manual, «Red virtual» (NAT, `192.168.XXX.0/24`, con
DHCP de la `.128` a la `.254`, sin IPv6) salvo en una cosa: `XXX` no sale de su
DNI, sino que es la primera red libre del servidor. La pregunta le dice cuál será.

Si su red se llama de otra forma, `ssoo-us provision` la encontrará igualmente
siempre que empiece por su nombre de usuario. Si tiene varias, o se llama de
otro modo, indíquela con `--red NOMBRE` (ver [opciones avanzadas](#opciones-avanzadas)).

## **3. Imagen cloud de Ubuntu 24.04**

Debe estar ubicada en el silo con el nombre que le da el boletín 2,
**noble-server-cloudimg-amd64.img**:

```
$HOME/imagenesMV/noble-server-cloudimg-amd64.img
```

**Si no está, `ssoo-us provision` la descarga** (unos 600 MB) la primera vez
que lo ejecute. Solo la guarda con ese nombre si la descarga termina bien y
es una imagen válida. Además, la compara con la suma que publica Ubuntu; si no
puede obtener esa suma, le avisa y sigue sin compararla. Si los profesores han
dejado una copia en `/home/ssoo-shared`, la copia de allí en lugar de
descargarla.

Si usa `--imagen debian12`, la imagen es
**debian12.qcow2** (unos 430 MB), y también la descarga si falta.

### Para obtenerlas usted mismo, si lo prefiere:

```bash
wget https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img \
     -O $HOME/imagenesMV/noble-server-cloudimg-amd64.img
wget https://cloud.debian.org/images/cloud/bookworm/latest/debian-12-generic-amd64.qcow2 \
     -O $HOME/imagenesMV/debian12.qcow2
```

(con `curl`, cambie `wget … -O FICHERO` por `curl -L … -o FICHERO`)

## **4. Su clave pública SSH**
En `$HOME/.ssh/id_rsa.pub`. Es la que le permite entrar en sus máquinas por SSH
sin contraseña. Si no tiene ninguna clave, `ssoo-us provision` le ofrece
crearla (sin contraseña) antes de empezar; también puede crearla usted con
`ssh-keygen`. Si tiene la privada (`~/.ssh/id_rsa`) pero ha perdido la
pública, **no genere otra** (perdería el acceso a las máquinas que ya tiene):
recupérela con `ssh-keygen -y -f ~/.ssh/id_rsa > ~/.ssh/id_rsa.pub`.

---

<a id="funcionamiento"></a>
# 2. ⚙️ Funcionamiento

`ssoo-us provision` trabaja siempre en su silo, `$HOME/imagenesMV`, esté en el
directorio que esté: allí crea los discos y los ficheros cloud-init, y allí
busca la imagen de partida (también la de `--base`).

```bash
ssoo-us provision [opciones] MAQUINA [IP]
ssoo-us provision [opciones] --gluster-cluster
ssoo-us provision [opciones] --examen-glusterfs
ssoo-us provision --listar
ssoo-us provision --eliminar MAQUINA [MAQUINA...]
ssoo-us provision --eliminar-todo
ssoo-us provision                       (asistente con menús)
```

De `MAQUINA` (por ejemplo `server1`) salen el nombre del dominio en libvirt
(`SU_USUARIO-server1`), el nombre de host (`server1`) y el disco principal
(`server1.qcow2`), que se crea en el silo como copia COW de la imagen cloud
(*copy-on-write*: el disco solo guarda lo que cambia respecto a la imagen)
(`noble-server-cloudimg-amd64.img`, o `debian12.qcow2` con `--imagen debian12`).

### Parámetros

| Parámetro | Descripción | Por defecto |
|-----------|-------------|-------------|
| `MAQUINA` | Nombre corto de la máquina: `server1`, `server2`, `gluster-base`... Solo letras, números y guiones | obligatorio |
| `IP` | IP fija dentro de su red virtual | DHCP |

### Opciones

| Opción | Descripción |
|--------|-------------|
| `--imagen IMAGEN` | Imagen de partida: `noble` (Ubuntu 24.04, por defecto) o `debian12` (Debian 12). Para la base GlusterFS hay además `ubuntu-base`, ver [infraestructura GlusterFS](#caso-cluster) |
| `--extra-disks` | Crea y conecta 6 discos extra de 40G (`vdb`..`vdg`). Ver [SERVER1 del boletín 2](#caso-server1) |
| `--glusterfs` | Construye una imagen base GlusterFS y deja solo el disco. Ver [solo la imagen base](#caso-imagen-base) |
| `--gluster-cluster` | Construye la infraestructura completa del boletín 2, epígrafe 2.4. Ver [infraestructura GlusterFS](#caso-cluster) |
| `--examen-glusterfs` | La infraestructura de los controles de GlusterFS, de cero. Ver [infraestructura de los controles](#caso-examen) |
| `--base FICHERO` | Imagen del silo de la que hacer la copia, en lugar de la imagen cloud. Con `--gluster-cluster`, los nodos parten de ella y no se construye la base. Se deduce de qué sistema es; si no se sabe, le avisa y puede indicarlo con `--imagen`. Ver [si ya tiene su imagen base](#caso-base-propia) |
| `--ssh-pass -` | Le pide una contraseña para `administrador` y permite entrar por SSH escribiéndola. Solo caracteres ASCII. También se puede escribir en la orden (`--ssh-pass CONTRASEÑA`), pero entonces la ven los demás usuarios del servidor mientras se ejecuta y queda en su historial. Si lo hace, `ssoo-us` le avisa |
| `--no-root` | No habilita al usuario `root` |
| `--no-virt-viewer` | No habilita la consola gráfica. La consola de texto (`virsh console`) sigue funcionando |
| `--no-ficha` | No guarda la [ficha de la máquina](#-la-ficha-de-la-máquina) (`MAQUINA-ficha.txt` en el silo) |
| `--limpiar` | Si ya existen los dominios o discos que se van a crear, los elimina antes, previa confirmación. **Solo esos** |
| `--si` | Da por contestadas que sí las confirmaciones de `--limpiar`, `--examen-glusterfs`, `--eliminar` y `--eliminar-todo`. Solo hace falta si lo lanza sin terminal (desde otro script): entonces, sin `--si`, no elimina nada. También crea sin preguntar el silo, la clave SSH y la red virtual si le faltan |
| `--listar` | Muestra sus máquinas (estado, IP, discos) y los discos del silo que no usa ninguna |
| `--eliminar MAQUINA...` | Elimina esas máquinas con sus discos, sus ficheros cloud-init y su ficha, previa confirmación |
| `--eliminar-todo` | Elimina todas sus máquinas con sus discos y ofrece borrar, en otra pregunta, los discos que queden sin máquina (con `--si` los borra sin preguntar) |
| `--menu` | Asistente con menús. Es lo que se abre al ejecutar `ssoo-us provision` sin argumentos |
| `-h`, `--help` | Ayuda |
| `--version` | Muestra la versión de `ssoo-us` |

Hay más opciones para casos particulares en [opciones avanzadas](#opciones-avanzadas).

### 🧭 Asistente con menús

Si ejecuta `ssoo-us provision` **sin argumentos** desde el servidor (o con
`--menu`), se abre un asistente con menús: usted elige qué quiere hacer (una
máquina, SERVER1 del boletín 2, la infraestructura GlusterFS, solo la imagen
base, ver o eliminar lo que tiene), rellena el nombre, la red (DHCP, o una IP
fija: le propone la primera libre de su red y le avisa enseguida si la que
escribe no vale) y las opciones, y antes de ejecutar le muestra **el comando
equivalente**, que es el que aprenderá a escribir. Todo lo que hace el
asistente se puede hacer con las opciones de la tabla anterior. Para crear algo
necesita su clave pública (`~/.ssh/id_rsa.pub`): si no tiene ninguna, le
ofrece crearla antes de empezar a preguntar.

Se maneja con el teclado o con el **ratón**:

| Tecla | Qué hace |
|-------|----------|
| `↑` `↓` | Moverse por la lista |
| `Espacio` (o un clic) | Marcar una opción |
| `Intro` | Seguir |
| `Tab` | Pasar a los botones |
| `Esc` | Volver atrás |
| `Ctrl+C` | Salir del asistente |

Cada paso tiene los botones **«Atrás»** y **«Siguiente»**. «Atrás» vuelve al
paso anterior sin perder lo que ya había escrito y, desde el primero, al menú
principal.

### ⏳ Qué pasa al ejecutarlo

Tras crear la máquina, `ssoo-us provision` **espera a que termine de
configurarse por dentro** (instalación de paquetes y ajustes iniciales). Suele
tardar entre uno y tres minutos; mientras tanto verá un contador. Después **la
apaga y la vuelve a arrancar**: así se reinicia con normalidad cuando la
reinicie desde dentro, y las instantáneas que tome después conservan ese
comportamiento. Al terminar muestra un resumen con los datos de la máquina y su
IP.

Si después de ese arranque la máquina no responde en cinco minutos, se da por
colgada: `ssoo-us provision` le avisa, la apaga a la fuerza y la arranca otra
vez, **una sola**, y vuelve a esperarla otros cinco minutos como mucho. No afecta a
la configuración, que ya había terminado. Si tampoco responde entonces, se lo dice
y la conserva: compruebe su estado con `virsh list --all`. Con
`--examen-glusterfs`, ese nodo queda sin su instantánea y la orden termina con el
[error 72](#codigos).

Puede lanzar la orden en segundo plano (con `&` al final, o con `Ctrl+Z` y después
`bg`). Añada `--si` si va a eliminar algo: si tiene que preguntarle, se queda
detenida hasta que la traiga con `fg`. No cierre la sesión hasta que termine: puede
interrumpirla, como `Ctrl+C`.

> ⚠️ Con `--no-wait` (o si la espera se agota) no se hace ese apagado y arranque
> final, y la máquina **se apagaría en su primer reinicio**. Cuando termine de
> configurarse, apáguela y arránquela usted: `virsh shutdown NOMBRE` y, ya apagada,
> `virsh start NOMBRE`.

> ⚠️ Si pulsa `Ctrl+C` mientras se crea la máquina, se deshace lo creado, y un
> segundo `Ctrl+C` no corta esa marcha atrás: espere a que termine. Durante la
> espera, en cambio, `Ctrl+C` deja de esperar y la máquina se conserva (como con
> `--no-wait`). Si libvirt deja de contestar, termina con el error 38. Si una
> máquina no se puede eliminar mientras se deshace lo creado (libvirt deja de
> contestar, falla al eliminarla o no se puede comprobar que es suya), puede
> seguir definida: se conservan sus discos y sus ficheros cloud-init, y le da la
> orden `--eliminar` para eliminarla después. Lo demás se borra. Una máquina con
> el mismo nombre que no ha creado esa orden (la de otro alumno con el mismo
> `--prefijo`) no se toca.

> ⚠️ Mientras se crean o se eliminan máquinas, **no lance otra orden que cree
> o elimine máquinas en su silo desde otra terminal** (tampoco la misma,
> creyendo que se ha colgado). La segunda no toca nada y termina con el error 24
> o, si choca con lo que la primera ya ha creado, con el 21. `--listar` y
> `--dry-run` sí se pueden usar. Cuando la máquina ya está creada y solo falta
> que se configure (el contador), puede crear otra, salvo mientras se configura
> la imagen base de GlusterFS. Pero si en ese momento repite la orden con
> `--limpiar`, elimina la máquina que se estaba configurando y se crea de
> nuevo: la primera orden le avisa y deja de ocuparse de ella.

> ⚠️ Si la máquina **se apaga durante la espera** (por ejemplo, porque la ha
> apagado o reiniciado usted), `ssoo-us provision` deja de esperarla, le avisa y lo
> pone en el resumen. Puede haber quedado a medio configurar: lo más seguro es
> repetir la orden añadiendo `--limpiar`. En la infraestructura GlusterFS se
> termina con los demás nodos, pero `--limpiar` los elimina y los vuelve a crear
> **todos**; con `--base gluster-base.qcow2` aprovecha la imagen base. Con
> `--examen-glusterfs`, repita la orden tal cual.

> ⚠️ Si no consta que la máquina haya quedado bien configurada (se apaga o
> desaparece durante la espera, otra orden la sustituye, cloud-init termina con
> errores, la espera se agota o, con `--examen-glusterfs`, algún nodo se queda sin
> la instantánea), la orden termina con el [error 72](#codigos), que enumera las
> máquinas afectadas y qué le pasa a cada una. Antes muestra el resumen y guarda
> la ficha de las que siguen existiendo, y lo creado se conserva. Si la espera se
> agota y el servidor está muy cargado, se lo dice: puede que la máquina solo
> necesite más tiempo. Espere a que termine y después apáguela y arránquela, como
> se explica arriba; con `--examen-glusterfs`, repita la orden. Con `--no-wait`,
> o si la máquina responde y no se ha podido consultar cloud-init (se da por
> terminada), termina sin error.

Mientras se crea una máquina, con el asistente o con una orden, `Ctrl+C` la
interrumpe y deshace lo creado (si vuelve a pulsarlo mientras se deshace, no se
interrumpe: espere a que termine). Cuando ya está creada y solo queda esperar a
que se configure, `Ctrl+C` deja de esperar, pero **la máquina se conserva** (y le
dice qué hacer con ella antes de tomar instantáneas). La imagen base de GlusterFS
es la excepción: también se deshace durante la espera.

### 📄 La ficha de la máquina

Ese resumen (IP, sistema, discos, cómo entrar, contraseñas) se guarda también en
su silo, en **`MAQUINA-ficha.txt`** (por ejemplo, `server1-ficha.txt`; en la
infraestructura GlusterFS, una por nodo), para que pueda consultarlo cuando
quiera:

```bash
cat ~/imagenesMV/server1-ficha.txt
```

Lleva también la fecha y la orden con la que se creó la máquina. Como puede
llevar contraseñas, solo la puede leer usted. Si la IP es por DHCP, puede cambiar
con el tiempo: la de ahora se la da `ssoo-us provision --listar`. `--eliminar`
la borra con la máquina. Si no la quiere, use `--no-ficha`.

### 🧹 Sobre `--limpiar`

`ssoo-us provision` siempre crea máquinas y discos **nuevos**. Si ya existe
alguno de los que va a crear, se detiene y le dice cuáles son y cómo
eliminarlos. Con `--limpiar` los elimina él, pero **únicamente esos**: nunca
toca otro dominio ni otro fichero de su silo. Antes de hacerlo le enseña la
lista y le pide confirmación por teclado. Y si uno de esos discos lo está usando
cualquier otra máquina del servidor, o es la imagen base de otras copias, no lo
borra: se detiene y se lo explica. Tampoco toca una máquina que se llame como
las suyas pero tenga sus discos fuera de su silo (puede ser de otro usuario).

Si la máquina que elimina tenía más discos que la que va a crear (por ejemplo,
seis discos extra y ahora ninguno), los que sobran no se eliminan: se lo dice
junto a la lista y, cuando la máquina ya está eliminada, le da la orden `rm` de
los que se pueden borrar, por si no los necesita. Con `--listar` los verá como
«disco suelto».

Si la orden construye una imagen base GlusterFS (`--glusterfs`, o
`--gluster-cluster` sin `--base`), lo que hay que eliminar lo elimina cuando la
base nueva está lista. Si ya tiene una, la nueva se construye aparte, con
`.nueva` en el nombre (`gluster-base.nueva.qcow2`; con `--glusterfs MAQUINA`,
`MAQUINA.nueva.qcow2`), y al final pasa a llamarse como la anterior. Si la
construcción falla o la corta, sus máquinas y sus discos siguen como estaban
(los ficheros cloud-init de la base se rehacen siempre). Al empezar solo elimina
la máquina que se llame como la base y los restos de una construcción anterior que
no terminó bien: su disco y la imagen `.nueva`.

Con la base lista, comprueba otra vez lo que va a eliminar. Si en esos minutos
otra máquina ha empezado a usar uno de los discos, o se ha hecho una copia de uno,
no elimina nada de lo anterior: error 21. Si falla después, mientras elimina lo
anterior o crea los nodos, el mensaje final dice qué se ha eliminado ya. En los
dos casos la base nueva se conserva, pero al repetir la orden se elimina y se
vuelve a construir. Por eso no debe usar la imagen `.nueva` con `--base`.

Con una IP fija, comprueba también que no la tenga ya otra de sus máquinas y que
no responda nada en ella.

### 🗂️ Ver y eliminar lo que ya tiene

```bash
ssoo-us provision --listar
```

Muestra sus máquinas (las que empiezan por `SU_USUARIO-` y tienen sus discos en
su silo), con su estado, su IP y
sus discos, y después los discos del silo que no usa ninguna máquina (por ejemplo
`gluster-base.qcow2`, que es la imagen de la que son copia los nodos, o las
imágenes cloud).

```bash
ssoo-us provision --eliminar server1
```

Elimina `SU_USUARIO-server1` con **todos** sus discos (los que tenga conectados,
según libvirt), sus ficheros cloud-init y su ficha, tras enseñarle la lista y pedir
confirmación. Si alguno de sus discos está fuera de su silo, no la elimina: no la
ha creado `ssoo-us` para usted. Puede indicar varias máquinas a la vez; para deshacer la
infraestructura GlusterFS entera:

```bash
ssoo-us provision --eliminar server1 server2 server3 server4 gluster-base
```

Nunca borra un disco que esté usando otra máquina (suya o no), ni una imagen de la
que dependan otras copias que se conservan, aunque sea a través de otra copia: en
ese caso lo conserva y le dice por qué. Si no puede comprobar qué máquinas usan
los discos (libvirt no responde), no elimina nada y termina con el error 38. Si
no puede leer de qué imagen es copia algún disco del silo que se conserva, no
elimina nada, termina con el error 22 y le dice qué disco es.

```bash
ssoo-us provision --eliminar-todo
```

Elimina todas sus máquinas con sus discos y, en una segunda pregunta, los discos del
silo que queden sin máquina (con `--si` **los borra también, sin preguntar**). Las
imágenes cloud (`noble-server-cloudimg-amd64.img` y `debian12.qcow2`) no se tocan nunca. Con `--dry-run`, las tres opciones solo enseñan
lo que harían.

Eliminar una máquina elimina también sus instantáneas, su estado guardado (el
que deja `virsh managedsave`), sus puntos de control y su NVRAM. Si libvirt no deja
eliminar alguna, `--eliminar` y `--eliminar-todo` siguen con las demás. Esa máquina
queda apagada, y se conservan sus discos, sus ficheros cloud-init, su ficha y la
imagen base de sus discos. Terminan con el error 22, que dice qué ha fallado, qué
se conserva y qué orden repetir; si vuelve a fallar, cómo eliminarla a mano.

---

<a id="casos-de-uso"></a>
# 3. 🧪 Casos de uso

---

## 🟦 **1️⃣ Máquina básica**

### **Ubuntu 24.04 con DHCP**

```bash
ssoo-us provision server1
```

### **Con IP fija**

```bash
ssoo-us provision server1 192.168.XXX.2
```

### **Debian 12**

```bash
ssoo-us provision --imagen debian12 server1 192.168.XXX.2
```

### **Permitiendo además entrar por SSH con contraseña**

```bash
ssoo-us provision --ssh-pass - server1
```

Le pide la contraseña (no se ve al escribirla).

---

<a id="caso-server1"></a>
## 🟩 **2️⃣ SERVER1 del boletín 2, epígrafe 2.1**

### **Máquina con IP fija y seis discos extra**

```bash
ssoo-us provision --extra-disks server1 192.168.XXX.2
```

Crea `SU_USUARIO-server1`, con Ubuntu 24.04, hostname `server1`, la IP `.2` de su red
y seis discos de 40G en el silo, `server1-vdb.qcow2`..`server1-vdg.qcow2`,
conectados como `vdb`..`vdg`. Queda lista para todo el resto del bloque:

- puede tomar y revertir **instantáneas** (`virsh snapshot-create-as … --atomic`)
  en cuanto termina, encendida o apagada;
- `root` tiene la contraseña `s1st3mas` en la consola, que es la que le pedirá la
  máquina si arranca en **modo de emergencia** (epígrafe 2.3);
- `apt` funciona, para instalar lo que pidan los ejercicios (por ejemplo, `lvm2`).

### **Si `server1` ya existía y quiere rehacerla desde cero**

```bash
ssoo-us provision --limpiar --extra-disks server1 192.168.XXX.2
```

---

<a id="caso-cluster"></a>
## 🟥 **3️⃣ Infraestructura GlusterFS (el clúster) del boletín 2, epígrafe 2.4**

### **Todo en un comando**

```bash
ssoo-us provision --gluster-cluster
```

Crea, en dos fases:

1. **Una imagen base** `gluster-base.qcow2` (Ubuntu 24.04, copia COW de la misma
   imagen cloud que SERVER1), con `glusterfs-server` instalado, `glusterd`
   habilitado, la zona horaria `Europe/Madrid` y el `machine-id` vacío. Se
   construye en una máquina provisional (`SU_USUARIO-gluster-base`) que, al terminar,
   se apaga y se elimina; el disco **se conserva**, porque los nodos son copias
   COW de él.
2. **Cuatro nodos** `SU_USUARIO-server1`..`SU_USUARIO-server4`, cada uno con:
   - IP fija `192.168.XXX.10`, `.11`, `.12` y `.13`
   - `/etc/hosts` con los cuatro nombres
   - 3 discos extra de 40G (`vdb`, `vdc` y `vdd`), formateados en xfs y montados
     en `/gluster1`, `/gluster2` y `/gluster3` desde `/etc/fstab`
   - `glusterd` en marcha, su propio `machine-id` y el cliente de Gluster
   - 1 vCPU y 1 GB de RAM

Los cuatro nodos arrancan en paralelo y se espera a que todos terminen. En total
tarda unos tres minutos.

> ⚠️ **No borre `gluster-base.qcow2`** mientras existan los nodos.

### **Variantes**

```bash
ssoo-us provision --gluster-cluster --discos-nodo 7          # 7 discos por nodo (vdb..vdh), como crea-entorno.sh (*)
ssoo-us provision --gluster-cluster --imagen ubuntu-base     # base hecha como en la construcción manual del boletín
```

(*) `crea-entorno.sh` es el script de los profesores, en `/home/ssoo-shared`, que
también monta el clúster.

Con `--imagen ubuntu-base`, la base es una **copia completa** (64G) de
`/home/ssoo-shared/ubuntu-base.qcow2`, la imagen del boletín 1, y en los nodos
`administrador` conserva la contraseña de esa imagen (que `sudo` pide); solo se
le añade la clave pública de su cuenta. Con `--discos-nodo`, solo los tres primeros discos se
formatean y se montan.

### **Si ya tenía máquinas de otros ejercicios**

Si existen `SU_USUARIO-server1`..`4` o sus discos, `ssoo-us provision` se detendrá
y se lo dirá. Para que los elimine él:

```bash
ssoo-us provision --limpiar --gluster-cluster
```

<a id="caso-base-propia"></a>
### **Si ya tiene su imagen base y solo quiere los nodos**

Con `--base` no se construye la base: los cuatro nodos se crean directamente
como copias de la imagen que indique, que **no se toca** (ni siquiera con
`--limpiar`). Tarda alrededor de un minuto.

```bash
ssoo-us provision --gluster-cluster --base gluster-base.qcow2
```

<a id="caso-imagen-base"></a>
### **Solo la imagen base**

```bash
ssoo-us provision --glusterfs gluster-base
```

Deja `gluster-base.qcow2` en el silo, sin máquina. Después puede crear los
nodos con el comando anterior, o hacerlo usted siguiendo el epígrafe 2.4 del
boletín 2. Para crear una máquina suelta a partir de esa imagen también sirve
`--base`:

```bash
ssoo-us provision --base gluster-base.qcow2 server1 192.168.XXX.10
```

<a id="caso-examen"></a>
## 🟪 **4️⃣ Infraestructura de los controles de GlusterFS**

```bash
ssoo-us provision --examen-glusterfs
```

Solo si se lo pide el profesor. Deja la infraestructura de los controles de
GlusterFS **recién creada, desde cero**, con una sola orden. No está en el
asistente.

**Qué hace, en este orden:**

1. **Le enseña lo que va a eliminar** de esta infraestructura y le pregunta: las
   máquinas `SU_USUARIO-server1`..`SU_USUARIO-server4`, sus discos
   (`server1.qcow2`, `server1-vdb.qcow2`...), la imagen base `gluster-base.qcow2`
   y sus fichas. **Se pierde todo lo que haya hecho en
   esas máquinas** (por ejemplo, el boletín 2). Si contesta que no, no crea ni
   elimina nada. Nunca toca otras máquinas ni otros ficheros de su silo. Si los
   cuatro nodos tienen ya la instantánea `estado_inicial`, le recuerda que para
   dejarlos como nuevos basta revertirla (ver abajo). Si el servidor está muy
   cargado, se lo avisa antes de preguntar: es probable que no dé tiempo.
2. **Construye la imagen base**, como en el [boletín 2](#caso-cluster): Ubuntu
   24.04 con `glusterfs-server` instalado y `glusterd` habilitado. Si ya tiene
   una, construye la nueva aparte (`gluster-base.nueva.qcow2`). La espera hasta
   15 minutos.
3. **Con la base lista, elimina lo anterior** y la base pasa a llamarse
   `gluster-base.qcow2`. Si la base no llega a estar lista (por ejemplo, con el
   servidor muy cargado), sus máquinas y sus discos siguen como estaban: solo
   habrá eliminado al empezar los restos de una construcción anterior que no
   terminó bien. Antes de eliminar, comprueba otra vez que nadie ha empezado a usar
   esos discos (si no, error 21, sin eliminar nada de ello). Si algo falla mientras
   los elimina, la base nueva se conserva y el mensaje final dice qué se ha
   eliminado ya.
4. **Crea los cuatro nodos** (a `server4` le instala además Podman) y espera a
   que terminen de configurarse. Después
   los apaga y los vuelve a arrancar, para que usen su configuración definitiva.
5. **Los apaga y toma de cada uno la instantánea `estado_inicial`**, con la
   máquina apagada. **Los deja apagados.**

**La infraestructura que queda:**

| | Cada nodo (`server1`..`server4`) |
|---|---|
| Máquina | `SU_USUARIO-server1`..`SU_USUARIO-server4`, con nombre de host `server1`..`server4` |
| IP fija | `192.168.XXX.10`, `.11`, `.12` y `.13` de su red |
| Sistema | Ubuntu 24.04, copia COW de `gluster-base.qcow2` |
| RAM y vCPU | 1 GB y 1 vCPU |
| Discos extra | **Siete** de 40G: `vdb`..`vdh` |
| Formateados | `vdb`, `vdc` y `vdd`, en xfs y montados en `/gluster1`, `/gluster2` y `/gluster3` (desde `/etc/fstab`) |
| Sin formatear | `vde`, `vdf`, `vdg` y `vdh`: sin particiones ni sistema de ficheros |
| GlusterFS | `glusterfs-server` instalado y `glusterd` habilitado (arranca con el nodo) |
| Podman | Instalado **solo en `server4`** |
| `/etc/hosts` | Con los cuatro nombres (`server1`..`server4`) y sus IP |
| Acceso | `ssh administrador@IP` con la clave pública de su cuenta (`sudo` sin contraseña); por consola, `root` con contraseña `s1st3mas`. Ver [accesos](#accesos) |

Tarda entre cuatro y cinco minutos. Al terminar enseña un resumen con todo esto y con las
órdenes de abajo, que queda también en la ficha de cada nodo
(`server1-ficha.txt`..`server4-ficha.txt`).

Para **arrancarlos** (en lugar de `SU_USUARIO`, su usuario, o su `--prefijo` si usó
uno):

```bash
for n in server1 server2 server3 server4; do virsh start SU_USUARIO-$n; done
```

Para **volver a dejarlos como recién creados** sin construirlos de nuevo, se
revierte la instantánea `estado_inicial` de los cuatro. Se pierde todo lo que haya
hecho en ellos. No hace falta apagarlos antes: los que estén encendidos se apagan.
Quedan apagados; después, arránquelos como arriba:

```bash
for n in server1 server2 server3 server4; do virsh snapshot-revert SU_USUARIO-$n estado_inicial; done
```

Si algún nodo se quedó sin la instantánea, el resumen ya le da la orden sin él.

> ⚠️ **No borre `gluster-base.qcow2`** mientras existan los nodos: son copias suyas.

**Opciones:** se combina solo con `--si`, `--prefijo`, `--ip-inicial`, `--red`,
`--ram`, `--vcpus`, `--no-root`, `--no-virt-viewer`, `--no-ficha` y `--dry-run`
(`--limpiar` se admite, pero no hace falta). Con cualquier otra opción de crear o
gestionar máquinas, o con un nombre de máquina, da el error 10 y no toca nada.
Con `--dry-run` le enseña lo que eliminaría y crearía, sin hacerlo.

**Crea lo mismo que** `ssoo-us provision --limpiar --gluster-cluster --discos-nodo
7`, que sigue funcionando igual, salvo dos cosas: esa orden no instala Podman en
`server4` y deja los nodos encendidos y sin instantánea.

**Si algo falla:**

- **Discos que no se pueden eliminar** (error 21): los usa otra máquina o hay
  copias suyas. Pasa, por ejemplo, con nodos hechos a mano cuyos discos se llaman
  de otra forma: elimínelos antes con `--eliminar`, que borra los discos que tienen
  conectados. Si los discos de una máquina suya están fuera del silo, tiene que
  eliminarla usted con `virsh`.
- **Algo responde ya en una IP** (error 42): suele ser un nodo hecho a mano que
  está encendido. Elimínelo también con `--eliminar`.
- **Un nodo se apaga durante la espera**: puede haber quedado a medio configurar.
  Repita la orden tal cual.
- **Podman sin confirmar en `server4`**: si no consta que cloud-init haya terminado
  bien en ese nodo (por ejemplo, porque no ha podido instalar Podman o no ha
  terminado a tiempo), el resumen no lo da por instalado. Compruébelo dentro con
  `podman --version`; si no está, repita la orden.
- **Algún nodo se queda sin la instantánea** (se agota la espera, no se apaga, no
  vuelve a responder tras el reinicio, falla la instantánea...): el resumen lo dice
  en su nota, junto con si ha quedado encendido o apagado. La orden para revertir
  solo lleva los nodos que la tienen. Lo más seguro es repetir la orden, que los
  elimina y los vuelve a crear todos (el resumen se la da). En algunos casos, el
  aviso le da también la orden para tomarla usted. La orden termina con el error 72.

---

<a id="accesos"></a>
# 4. 🔐 Accesos configurados

## Usuario `administrador`

| Acceso | Requisitos | Estado |
|--------|------------|--------|
| SSH con la clave pública de su cuenta | Ninguno | ✔ Siempre |
| SSH escribiendo contraseña | `--ssh-pass` | ✔ con la contraseña que elija |
| Consola (`virsh console` / virt-viewer) | `--ssh-pass` | ✔ con la contraseña que elija |

## Usuario `root`

| Acceso | Requisitos | Estado |
|--------|------------|--------|
| SSH | – | ❌ Prohibido |
| Consola (`virsh console` / virt-viewer) | Ninguno | ✔ contraseña `s1st3mas` |

Con `--no-root`, el usuario `root` queda sin contraseña y no se puede entrar con
él por ningún medio.

En las máquinas hechas con `--imagen ubuntu-base`, `administrador` tiene además la
contraseña de esa imagen (la del boletín 1), con la que puede entrar por SSH y por
consola, y que `sudo` le pide. Con `--no-virt-viewer`, la máquina no tiene consola gráfica;
`virsh console` sigue funcionando.

### Ejemplos

```bash
ssh administrador@192.168.XXX.Y
virsh console SU_USUARIO-server1
virt-viewer --connect qemu+ssh://SU_USUARIO@soserver.lsi.us.es/system SU_USUARIO-server1
```

> 💡 Si al conectar por SSH ve un aviso `REMOTE HOST IDENTIFICATION HAS CHANGED`,
> es que esa IP la tuvo antes otra máquina suya. `ssoo-us provision` le avisa al
> terminar y le da el comando `ssh-keygen -R` para resolverlo.

> 💡 De `virsh console` se sale con `Ctrl+]`. En un teclado de Mac esa tecla es
> `⌥ Option + Shift + 9` y la combinación no funciona: cambie el carácter de
> escape al entrar, y salga entonces con `Ctrl+G`:
> ```bash
> virsh -e '^G' console SU_USUARIO-server1
> ```
> No use `Ctrl+X`: es la que cierra `nano` y, dentro de la consola, cerraría la
> consola en lugar del editor.

<a id="actualizaciones"></a>

## Actualizaciones

Todas las máquinas se crean con las actualizaciones automáticas desactivadas:
los temporizadores `apt-daily.timer` y `apt-daily-upgrade.timer` desactivados y
el fichero `/etc/apt/apt.conf.d/99ssoo-us-sin-actualizaciones`, con el que la
máquina no se actualiza aunque se lancen. Así no reinician los servicios por su
cuenta (en los nodos GlusterFS, `glusterd`) ni cargan el servidor. El paquete
`unattended-upgrades` sigue instalado y su servicio, activo.

Tampoco se refresca sola la lista de paquetes: antes de instalar uno, ejecute
`sudo apt update` (si no, unos días después de crear la máquina `apt install`
puede dar errores 404). Para actualizar una máquina:

```bash
sudo apt update && sudo apt upgrade
```

En la imagen base GlusterFS y en los nodos, además, `glusterd` no tiene límite
de reinicios (fichero `/etc/systemd/system/glusterd.service.d/ssoo-us-sin-limite.conf`):
al actualizar, se reinicia en cada tanda de paquetes que toca una de sus
bibliotecas, y con el límite de Ubuntu (seis veces por hora) se quedaría parado.

Las máquinas creadas con una versión anterior de `ssoo-us` siguen con las
actualizaciones automáticas y, en los nodos GlusterFS, con el límite de
reinicios de `glusterd`: para tener lo anterior, vuelva a crearlas.

---

<a id="archivos"></a>
# 5. 🧩 Archivos generados

En el silo:

```
noble-server-cloudimg-amd64.img   imagen cloud de Ubuntu 24.04 (la descarga ssoo-us)
debian12.qcow2                    imagen cloud de Debian 12 (solo con --imagen debian12)
server1.qcow2                     disco principal (copia COW de la imagen cloud)
server1-vdb.qcow2 … server1-vdg.qcow2   discos extra, si se pidieron
server1-ficha.txt                 la ficha de la máquina (salvo con --no-ficha)
cloudinit-SU_USUARIO-server1/
 ├── cip-user.yaml
 ├── cip-meta.yaml
 └── cip-net.yaml                 solo si hay IP estática
```

Mientras se construye una imagen base GlusterFS, su carpeta tiene además el fichero
`base-en-construccion`. Si la construcción falla y la máquina se conserva, con él
`ssoo-us provision` reconoce que esa base no llegó a quedar lista.

Además, `ssoo-us provision` deja en el silo un fichero oculto, `.ssoo-us.lock`,
con el que una orden que crea o elimina máquinas sabe si hay otra en marcha
(error 24). No lo borre: si lo borra con una orden en marcha, la siguiente no
la vería.

Fuera del silo, en su cuenta, `ssoo-us provision` lleva un registro de lo que
hace cada ejecución: `~/.cache/ssoo-us/provision.log` (solo lo puede leer usted).
Guarda la orden (sin la contraseña de `--ssh-pass`), cada máquina, disco,
imagen y carpeta de cloud-init que crea o elimina, en el momento de hacerlo,
cómo terminó (con el mensaje de error, si lo hubo), cada vez que tiene que
repetir la creación de una máquina porque libvirt estaba ocupado con otra, el
estado y el tiempo de procesador de la que no responde tras el arranque final y,
si ha fallado la herramienta, el detalle del fallo. Si algo sale mal, envíe a su profesor sus
últimas líneas: `tail -n 40 ~/.cache/ssoo-us/provision.log`. Cuando pasa de 1 MB se guarda como
`provision.log.1`, que sustituye al anterior, y se empieza otro. El asistente
no escribe en él: cada orden que lanza deja su parte.

Los discos extra se llaman siempre `MAQUINA-vdX.qcow2`, que es el nombre que
usan los ejercicios del boletín (por ejemplo, `virsh detach-disk SU_USUARIO-server1
$PWD/server1-vdb.qcow2`).

Con `--gluster-cluster` se genera un directorio `cloudinit-*` por máquina (la
base y cada nodo), los discos `server1.qcow2`..`server4.qcow2` con sus
`serverN-vdb.qcow2`..`serverN-vdd.qcow2` (hasta `vdh` con `--discos-nodo 7` o
`--examen-glusterfs`), y queda además `gluster-base.qcow2`, la
imagen de la que son copia los cuatro nodos. Con `--dry-run`, los ficheros van a `cloudinit-*.dry-run/`;
esos directorios los puede borrar cuando quiera.

> ⚠️ Los ficheros `cloudinit-*` contienen las contraseñas en texto plano, así que
> el directorio se crea con permisos `700` (solo usted puede leerlo). Recuerde que
> el servidor de la asignatura es compartido con el resto de la clase.

---

<a id="codigos"></a>
# 6. 🧨 Códigos de error

| Código | Descripción | Solución |
|--------|-------------|-----------|
| **1** (u otro que no esté en esta tabla) | La herramienta, o una orden que lanza (`virt-install`, `qemu-img`, `cp`), ha terminado de forma inesperada | Avise a su profesor con la orden que ha usado y el fichero `~/.cache/ssoo-us/provision.log` |
| **2** | `ssoo-us` sin subcomando, o con uno que no existe. Si lo que se escribió es una opción de `provision`, el mensaje propone la orden con `provision` | `ssoo-us provision …`, `ssoo-us diagnosis …` o `ssoo-us acceso …`; consulte `ssoo-us -h` |
| **10** | Faltan o sobran parámetros, opciones incompatibles, una `--imagen` que no existe o una máquina llamada como una imagen cloud. También si falta el nombre porque `--ssh-pass` se ha quedado con él como contraseña | Revise la sintaxis: `MAQUINA [IP]`; para escribir la contraseña por teclado, `--ssh-pass -` |
| **11** | Falta el valor de una opción, o está vacío | Escríbalo después de la opción, separado por un espacio |
| **12** | Opción desconocida, obsoleta, escrita con `=` o con una raya (`—`) en lugar de los guiones, como pasa al copiarla de un PDF. Si se parece a una opción de verdad, el mensaje la propone | Consulte `-h`; las opciones van separadas de su valor por un espacio, y sus guiones (`--extra-disks`, `-h`) se escriben a mano |
| **13** | RAM, vCPUs, `--discos-nodo` o `--ip-inicial` no válidos | Números; de 512 a 4096 MB y de 1 a 4 vCPU; de 3 a 7 discos por nodo; IP inicial de 2 a 250 |
| **14** | Contraseña con caracteres no ASCII | Sin tildes ni `ñ`: no podría teclearla en la consola |
| **15** | Tamaño de disco no válido, o menor que la imagen de partida | Formato `40G`, `20G`, `512M`; nunca menor que la imagen |
| **16** | Nombre de disco o de imagen no válido | Solo el nombre del fichero, sin rutas |
| **20** | Nombre de máquina o prefijo (`--prefijo`) no válido, o copiado de la documentación con el hueco (`SU_USUARIO-server1`): al crear, el nombre no puede empezar por `usuario-`, `su_usuario-` ni `uvus-` | Solo letras, números y guiones; sin su usuario delante |
| **21** | Ya existe el dominio o algún disco, o un disco lo usa otra máquina | El mensaje indica cómo eliminarlos, o use `--limpiar` (con `--examen-glusterfs` ya va incluido). Si ya lo usaba, elimine antes con `--eliminar` las máquinas que usan esos discos o sus copias y repita la orden |
| **22** | No hay nada que eliminar, o no se ha podido eliminar | Compruebe el nombre con `--listar`, o siga lo que dice el mensaje |
| **23** | Había que confirmar y no hay terminal para preguntar | Ejecútelo desde una terminal, o añada `--si` si de verdad quiere hacerlo sin preguntas |
| **24** | Hay otra ejecución suya de `ssoo-us provision` creando o eliminando máquinas en su silo | Espere a que termine y vuelva a lanzar la orden; el mensaje dice cómo comprobar si sigue en marcha |
| **30** | No existe el silo (y no ha querido que lo cree, o no hay terminal para preguntarle), o no se puede escribir en él | Crear `$HOME/imagenesMV` y mapearlo en el hipervisor |
| **31** | No existe la clave pública (y no ha querido que la cree, o no hay terminal para preguntarle), o el fichero no contiene una sola clave | `ssh-keygen`; con la privada y sin la pública, `ssh-keygen -y -f ~/.ssh/id_rsa > ~/.ssh/id_rsa.pub` |
| **32** | En el disco del servidor donde está su silo, que comparte con los demás usuarios, quedan menos de 2 GiB libres: no hay sitio para descargar la imagen y crear los discos | Vea sus máquinas y sus discos con `--listar` y elimine los que no use con `--eliminar`. `--limpiar` no basta: elimina después de esta comprobación, así que la máquina que vaya a rehacer, elimínela antes. Si con eso no basta, avise a su profesor |
| **36** | La imagen cloud del silo ya se ha usado como disco de una máquina (es el disco de una máquina suya o la tiene abierta una encendida, tiene instantáneas, depende de otra imagen o la han agrandado): sobre ella, cloud-init no llegaría a terminar | Apartarla con otro nombre, sin borrarla, con el `mv` que da el mensaje, y repetir la orden: se descarga una limpia. Si es el disco de una máquina, eliminar antes esa máquina o avisar al profesor |
| **37** | No se ha podido descargar la imagen base, no coincide con su suma publicada, o la que hay está corrupta | El mensaje indica el `wget` manual, o el `rm` para que se vuelva a descargar |
| **38** | Faltan herramientas (incluido `wget`/`curl` para descargar la imagen, o `prompt_toolkit` para el asistente), no hay conexión con libvirt, libvirt (o `qemu-img`) no contesta a tiempo, o libvirt no ha aceptado crear la máquina en 5 intentos porque estaba creando a la vez las de otros usuarios | Si libvirt no contesta o estaba ocupado, repita la orden dentro de un rato; si falta algo o sigue pasando, avise a su profesor |
| **39** | La imagen indicada con `--base` no existe, no es un `qcow2`, le falta la imagen de la que es copia o es el disco de una máquina; o no está `/home/ssoo-shared/ubuntu-base.qcow2` (con `--imagen ubuntu-base`) | Revise el nombre; debe estar en el silo. Sin ubuntu-base, use la imagen por defecto |
| **40** | No se encuentra su red virtual (y no ha querido que la cree, o no hay terminal para preguntarle), el nombre dado a `--red` no es válido, o no se ha podido crear la red | Créela con el nombre `SU_USUARIO-red`, o use `--red` |
| **41** | IP no válida, con la máscara (`/24`) o fuera de su red | El mensaje indica las IPs libres de su red |
| **42** | IP ocupada: por el DHCP, por una reserva, por otra de sus máquinas o por algo que ya responde en ella | El mensaje indica las IPs libres de su red (y, en el clúster, qué `--ip-inicial` usar) |
| **43** | No se puede interpretar la red | Revisar `virsh net-dumpxml SU_USUARIO-red` |
| **44** | Tiene varias redes virtuales | Indique cuál con `--red` |
| **45** | Su red virtual está inactiva | `virsh net-start SU_USUARIO-red` |
| **70** | La imagen base GlusterFS no ha confirmado que haya terminado, se ha apagado o eliminado antes de tiempo, o no se ha apagado al pedírselo | Sus máquinas y sus discos de antes se conservan. Si el mensaje dice que el servidor está muy cargado, repita la orden más tarde; si no, reinténtelo. Si se repite, avise a su profesor |
| **71** | cloud-init ha fallado en la imagen base GlusterFS | La máquina se conserva: revísela con `virsh console`; después repita con `--limpiar` (con `--examen-glusterfs`, la misma orden) |
| **72** | Se ha creado, pero no consta que haya quedado bien configurada: se ha apagado o eliminado durante la espera, otra orden la ha sustituido, cloud-init ha terminado con errores, la espera se ha agotado o, con `--examen-glusterfs`, algún nodo se ha quedado sin la instantánea | Si el mensaje dice que el servidor está muy cargado, puede que solo necesite más tiempo. Lo creado se conserva, y el resumen se muestra para las máquinas que siguen existiendo. Siga los avisos de la espera; para examinar por dentro una que siga encendida, el mensaje le da la orden `ssoo-us diagnosis` (sin `--prefijo`) |
| **130** | La ha interrumpido con `Ctrl+C` (o se ha cerrado la terminal) | Se deshace lo creado en esa ejecución, salvo que la creación ya estuviera completa |
| **141** | Se ha cerrado la orden que recibía su salida (un `\| head` que ya ha terminado, o un `\| tee` al que ha cortado el mismo `Ctrl+C`) | Como con `Ctrl+C`: se deshace lo creado, salvo que la creación ya estuviera completa |

Los de `ssoo-us diagnosis` son otros: ver [su referencia](diagnosis.md#resultado).

---

<a id="opciones-avanzadas"></a>
# 7. 🔧 Opciones avanzadas

No las necesita en los [casos de uso](#casos-de-uso).

| Opción | Descripción |
|--------|-------------|
| `--dry-run` | Comprueba los datos y muestra lo que se haría, **sin crear nada** |
| `--no-wait` | No espera a que la máquina termine de configurarse (no válida con `--glusterfs`; con `--gluster-cluster` solo afecta a los nodos: la imagen base se espera siempre) |
| `--red NOMBRE` | Red virtual a usar, si no se llama `SU_USUARIO-red` o tiene varias |
| `--prefijo PREFIJO` | Sustituye a su usuario en los nombres de todo lo que se crea (dominios y discos). Ver abajo |
| `--disco NOMBRE` | Nombre del disco principal (por defecto `MAQUINA.qcow2`) |
| `--tam TAMAÑO` | Tamaño del disco principal (por defecto `40G`, o el de la imagen de partida si es mayor) |
| `--discos-nodo N` | Discos extra por nodo del clúster, de 3 a 7 (por defecto 3; con 7, como `crea-entorno.sh`) |
| `--ip-inicial N` | IP del primer nodo del clúster: `.N`, `.N+1`… (por defecto 10). Solo si el DHCP de su red ocupa las `.10`–`.13`; se le dice qué número usar |
| `--ram MB` | Memoria (por defecto 2048; en el clúster, 1024 por nodo; como mucho 4096) |
| `--vcpus N` | vCPUs (por defecto 2; en el clúster, 1 por nodo; como mucho 4) |

### `--dry-run`

Ejecuta todas las comprobaciones, genera los ficheros cloud-init y muestra el
comando `virt-install` exacto que se lanzaría, pero **no crea la máquina, ni los
discos, ni la red, ni modifica nada de lo que tiene**: solo escribe los ficheros
de la simulación. Sirve para comprobar que los datos son correctos
antes de invertir un par de minutos, y para ver el comando que hay detrás.

```bash
ssoo-us provision --dry-run --extra-disks server1 192.168.XXX.2
ssoo-us provision --dry-run --gluster-cluster
```

Los ficheros de la simulación se escriben en `cloudinit-DOMINIO.dry-run/`, así
que nunca sobrescriben los de una máquina que ya exista. Combinado con
`--limpiar`, solo enumera lo que se eliminaría y los discos que quedarían sueltos.

### `--no-wait`

Devuelve el control en cuanto la máquina está creada. Tenga en cuenta que entonces
la máquina **seguirá configurándose por dentro** durante un rato: si entra
enseguida, puede que los paquetes instalados por cloud-init todavía no estén
disponibles.

### `--prefijo`

Por defecto las máquinas se llaman `SU_USUARIO-MAQUINA` y los discos `MAQUINA.qcow2`.
Con `--prefijo PREFIJO`, el prefijo sustituye a su usuario en **todo lo que se
crea**: dominios `PREFIJO-MAQUINA`, discos `PREFIJO-MAQUINA.qcow2` y
`PREFIJO-MAQUINA-vdb.qcow2`, imagen base `PREFIJO-gluster-base.qcow2` y directorios
`cloudinit-PREFIJO-*`. Así puede tener dos juegos de máquinas en el mismo silo sin
que se pisen, y `--limpiar` nunca toca los del otro prefijo. El hostname (`server1`) y
la red no cambian. Si además usa `--disco`, ese nombre manda tal cual, sin prefijo.

```bash
ssoo-us provision --prefijo demo --gluster-cluster
```

crea `demo-gluster-base.qcow2` y `demo-server1`..`demo-server4` (con `demo-server1.qcow2`,
`demo-server1-vdb.qcow2`, etc.) dejando intactos sus `SU_USUARIO-server1`..`4`.
Las fichas se llaman `demo-server1-ficha.txt`, etc. Para ver o eliminar esas
máquinas, repita el prefijo:

```bash
ssoo-us provision --prefijo demo --listar
ssoo-us provision --prefijo demo --eliminar server1 server2 server3 server4 gluster-base
```
