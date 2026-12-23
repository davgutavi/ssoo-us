# Cambios de ssoo-us

Lo que trae cada versión para quien usa la herramienta. La versión instalada
la da `ssoo-us --version`. Cómo está hecha cada cosa, en
[DESARROLLO.md](DESARROLLO.md).

## Sin publicar

Mensajes de error para las equivocaciones habituales:

- Una opción copiada de un PDF, con una raya (`—extra-disks`) en lugar de los
  guiones, se explica y se da escrita bien (error 12).
- En `provision`, una opción mal escrita propone la parecida (`--extra-disk`:
  «¿Quería decir --extra-disks?»), salvo `--si`, que no se propone nunca, y
  `--ayuda` remite a `-h` (error 12).
- Una opción de `provision` escrita sin el subcomando (`ssoo-us --extra-disks
  server1`) propone la orden con `provision`.
- Al crear, un nombre que empieza por el hueco de la documentación
  (`SU_USUARIO-server1`, `USUARIO-server1`, `UVUS-server1`) explica que solo va
  el nombre corto (error 20). Por eso no se puede crear una máquina cuyo nombre
  empiece por `usuario-`, `su_usuario-` o `uvus-`; las que ya existan se
  eliminan con `--eliminar` como cualquier otra.
- Si `--ssh-pass` se queda con el nombre de la máquina como contraseña, se dice
  así y se propone `--ssh-pass -`, sin repetir lo que se tomó como contraseña
  (error 10).
- Una IP con la máscara (`192.168.XXX.2/24`) pide escribirla sin ella: en
  `provision` (error 41) y en `--ip` de `diagnosis` y `acceso`.

Varios alumnos creando máquinas a la vez:

- Si libvirt rechaza la creación de una máquina porque en ese mismo momento
  está creando otra de otro usuario del servidor, `provision` lo vuelve a
  intentar tras unos segundos (hasta 5 intentos en total) y lo dice en pantalla. Si no
  lo consigue, termina con el error 38, que explica que es pasajero y que basta
  con repetir la orden.

`provision`:

- Con `--limpiar`, si la máquina anterior tenía más discos que la nueva, dice
  cuáles quedan sueltos en el silo y, una vez eliminada la máquina, da la orden
  para borrarlos. No los elimina.
- Con `--limpiar` o `--examen-glusterfs`, cuando la imagen base GlusterFS nueva
  está lista, comprueba otra vez lo que va a eliminar. Si mientras tanto otra
  máquina ha empezado a usar uno de esos discos, o se ha hecho una copia, no
  elimina nada de lo anterior y termina con el error 21.
- Si hay máquinas que son copia de `gluster-base.nueva.qcow2`, el error 21 lo
  dice antes de eliminar nada, con la orden para eliminarlas. Esa imagen no se
  propone para `--base`.
- La imagen base que terminó con errores (error 71) no se propone para
  reutilizarla, y con `--limpiar` se elimina al empezar, con su máquina. Si se
  indica con `--base`, el error 39 da la orden para volver a construirla.
- Si la imagen base no llega a estar lista, el mensaje final distingue los
  restos que ha eliminado para construirla de lo que sigue como estaba.
- Si se agota la espera y el servidor está muy cargado, lo dice con sus cifras,
  en el aviso y en el error 72.
- Tras el arranque final, «✔ … reiniciada» sale solo para las máquinas que
  vuelven a responder.
- Si tras el arranque final una máquina no responde en cinco minutos, la apaga a
  la fuerza y la arranca otra vez, una sola, antes de darla por perdida. En
  `--examen-glusterfs`, si entonces responde, el nodo queda con su instantánea.
- Se puede lanzar en segundo plano (`&`, o Ctrl+Z y `bg`). Si tiene que preguntar
  algo (sin `--si`, o la contraseña de `--ssh-pass -`), se detiene hasta que se trae
  con `fg`.

`diagnosis` y `acceso`:

- En una máquina creada con `provision` que no tiene su clave (por ejemplo,
  porque la ha regenerado), `diagnosis`, con la máquina apagada, da los pasos
  para añadirla sin volver a crearla. Cuando sí hay que crearla de nuevo, dice qué se pierde.
- Si falta alguno de los discos de la máquina, `diagnosis` y, con la máquina
  apagada, `acceso` dicen cuál y qué hacer. Es un `ERROR` (código 1).
- `acceso` encuentra la IP fija de una máquina creada con `provision` aunque
  esté en modo de emergencia.

## 1.8.0 (2026-12-17)

`provision`:

- Trata al alumno de usted, como `diagnosis`, `acceso` y el manual. En la
  documentación, el usuario de los ejemplos es `SU_USUARIO`.
- **Error 72** si la máquina se ha creado pero no consta que haya quedado bien
  configurada: se apagó o desapareció durante la espera, otra orden la
  sustituyó, cloud-init terminó con errores, la espera se agotó o, con
  `--examen-glusterfs`, un nodo quedó sin la instantánea inicial. Sale al
  final, después del resumen y de la ficha, con la lista de máquinas y el
  motivo de cada una; lo creado se conserva.
- **Error 24** si otra ejecución está creando o eliminando en el mismo silo:
  una sola a la vez por silo.
- Un **registro** de cada ejecución en `~/.cache/ssoo-us/provision.log`: lo
  que ha creado o eliminado, cómo terminó y, si falla la herramienta, la traza.
- Si se interrumpe la orden (Ctrl+C, o se cierra la orden que recibe su
  salida), la marcha atrás termina siempre y solo elimina las máquinas que creó
  esa ejecución. Si se interrumpe con la creación ya completa, o libvirt deja
  de contestar durante la espera, las máquinas se conservan y se avisa si a
  alguna le falta quitar el medio de cloud-init. `--listar` con la salida
  cortada sale sin más.
- No elimina nada si no puede comprobar qué discos están en uso (libvirt no
  contesta, un disco del silo no se puede leer). Si una máquina no se puede
  eliminar, conserva también la imagen base de sus discos.
- `--eliminar` elimina también las máquinas con estado guardado y sigue con
  las demás si una falla.
- `--listar` da la IP fija de una máquina aunque su agente no conteste.
- Aviso cuando la contraseña de `--ssh-pass` va escrita en la orden: la ven los
  demás usuarios del servidor (`--ssh-pass -` la pide por teclado).
- `virsh` y `qemu-img info` tienen límite de tiempo.
- **Error 36** si la imagen cloud del silo ya se ha usado como disco de una
  máquina (es el disco de una máquina suya o la tiene abierta una encendida,
  tiene instantáneas, depende de otra imagen o la han agrandado): sobre ella
  cloud-init no llegaría a terminar. Para antes de crear nada (también con
  `--dry-run`) y no toca la imagen. Si no es el disco de ninguna máquina, da el
  `mv` para apartarla y que se descargue una limpia.
- `--ram` admite como mucho 4096 MB y `--vcpus`, como mucho 4 (error 13): el
  servidor es de todos.
- **Error 32** si en el disco del servidor donde está el silo quedan menos de
  2 GiB libres: se detiene antes de descargar la imagen o crear discos (también
  con `--dry-run`) y dice cómo ver y eliminar lo que ocupa.
- Al construir una imagen base GlusterFS (`--glusterfs`, `--gluster-cluster`
  y `--examen-glusterfs`) con `--limpiar`, lo anterior se elimina cuando la
  base nueva está lista: si no llega a estarlo, se conserva.
- A la imagen base GlusterFS se la espera hasta 15 minutos.
- Con el servidor muy cargado, `--gluster-cluster` y `--examen-glusterfs` lo
  avisan al empezar, y el error 70 lo dice con sus cifras.
- `--examen-glusterfs` recuerda, si los cuatro nodos ya tienen la instantánea
  `estado_inicial`, que basta revertirla para dejarlos como nuevos.
- Todas las máquinas se crean con las actualizaciones automáticas desactivadas
  (`apt-daily.timer`, `apt-daily-upgrade.timer` y un fichero de configuración
  de apt): antes de instalar un paquete, `sudo apt update`; para actualizar,
  `sudo apt update && sudo apt upgrade`. El paquete `unattended-upgrades` sigue
  instalado. Las máquinas que ya existían no cambian: para tenerlo, vuelva a
  crearlas.
- En la imagen base GlusterFS y en los nodos, `glusterd` no tiene límite de
  reinicios: al actualizar a mano, los paquetes que tocan sus bibliotecas lo
  reinician y sigue en marcha. Los nodos que ya existían no cambian: para
  tenerlo, vuelva a crearlos.
- Si algo falla después de que `--limpiar` haya eliminado lo que había, el
  mensaje final dice qué se ha eliminado y qué sigue como estaba, y pide repetir
  la orden.

`diagnosis` y `acceso`:

- Si falla la herramienta, terminan con un mensaje y el código 2 (con
  `--depurar`, también la traza); con Ctrl+C, con el 130; con la salida
  cortada, con el 141 y sin mensaje.
- En la ayuda, el usuario de los ejemplos es `SU_USUARIO`.
- `diagnosis`, al recorrer las máquinas del servidor, solo se salta las que su
  dueño acaba de eliminar; cualquier otro problema con libvirt termina con el
  código 2.
- `acceso` aconseja también `ssoo-us provision --listar` para ver la IP.
- `diagnosis` reconoce las máquinas creadas con `ssoo-us provision`, también
  los nodos del clúster GlusterFS (si ya existe, lo dice en la cabecera). Su
  disco, sus archivos de cloud-init, su RAM, sus vCPU y su orden de
  `virt-install` no se comparan con el manual, y para rehacer una da la orden
  de `provision` con `--limpiar` y sin `--si` (en un nodo, avisando de que
  rehace los cuatro).

Instalación (`tools/instalar.sh`): ejecuta Python con `-I`, sin leer variables
ni módulos del entorno de quien instala, y solo instala copias que nadie más
puede cambiar.

## 1.7.1 (2026-12-10)

- `provision` conecta los discos con `discard=unmap` y `detect_zeroes=unmap`:
  los bloques de ceros que escribe la máquina y lo que descarta (`fstrim`,
  `lvremove`) no ocupan sitio en el silo.
- `diagnosis` termina las órdenes que ha lanzado si se interrumpe.

## 1.7.0 (2026-12-09)

- `--examen-glusterfs` instala además Podman en `server4`. La orden larga
  (`--limpiar --gluster-cluster --discos-nodo 7`) y `--gluster-cluster` no
  cambian. El resumen y la ficha solo dan Podman por instalado si consta que
  cloud-init terminó bien en `server4`.

## 1.6.0 (2026-12-04)

- `provision --examen-glusterfs`: la infraestructura de los controles de
  GlusterFS con una orden. Equivale a `--limpiar --gluster-cluster
  --discos-nodo 7` y solo admite las opciones que no cambian el estado de
  partida. Entrega los nodos apagados, cada uno con la instantánea
  `estado_inicial`, y el resumen y la ficha dan las órdenes para arrancarlos y
  volver a ella.

## 1.5.0 (2026-12-03)

- `provision` deja de esperar a una máquina que se apaga o se elimina durante
  la espera, avisa y lo pone en el resumen y en la ficha; en el clúster sigue
  con los demás nodos y dice que `--limpiar` los rehace todos.

## 1.4.2 (2026-12-02)

No tiene etiqueta en el repositorio: la fecha es la de su commit.

- `acceso`, al mandar al procedimiento R, dice «si no se la ha dado ya».

## 1.4.1 (2026-12-02)

- Las referencias a la FAQ del manual van sin número: con su título o el
  código de la FAQ (N3, P4…).
- `acceso` da siempre los pasos de la consola y, si `root` no tiene
  contraseña, antes el procedimiento R.
- La ayuda de `provision` dice que `--eliminar-todo` pregunta aparte por los
  discos sin máquina, y que con `--si` los borra sin preguntar.

## 1.4.0 (2026-11-30)

- `diagnosis` funciona desde cualquier directorio: revisa el actual si tiene
  archivos de cloud-init o es un silo y, si no, el silo del alumno, y lo dice
  en la cabecera con el `cd` que hay que hacer antes de copiar las soluciones.

## 1.3.0 (2026-11-27)

- Si el alumno no tiene silo o red virtual, `provision` ofrece crearlos, con
  una pregunta para cada uno: `~/imagenesMV` con el silo
  `USUARIO-imagenesMV`, y `USUARIO-red` (NAT) en la primera 192.168.X.0/24
  libre del servidor.
- La imagen cloud descargada o copiada, y las copias de `ubuntu-base`, quedan
  en 0644 sea cual sea la umask.
- `--menu` sin silo abre el asistente, que ofrece crearlo al elegir una opción
  de crear.

## 1.2.0 (2026-11-24)

- `provision` ofrece crear la clave SSH si no hay ninguna, y si está la
  privada sin la pública dice cómo recuperarla.
- El resumen final se guarda en el silo, en `MAQUINA-ficha.txt` (`--no-ficha`
  para no guardarlo), y `--eliminar` la borra con la máquina.

## 1.1.1 (2026-11-24)

- El asistente comprueba la clave pública antes de las pantallas de crear.

## 1.1.0 (2026-11-23)

- `ssoo-us acceso`: por qué no se puede entrar por SSH en una máquina, con la
  sección del manual de cada error. Si la huella de la máquina en
  `known_hosts` ha cambiado y el reintento entra, no sigue revisando la
  clave.

## 1.0.0 (2026-11-16)

- `ssoo-us provision`, con las mismas opciones que `ci-provision.sh` 3.0.x y
  el asistente de menús (`--menu`, o sin argumentos).
- `ssoo-us diagnosis`, la revisión de una máquina construida a mano, como
  `ci-diagnosis`.
