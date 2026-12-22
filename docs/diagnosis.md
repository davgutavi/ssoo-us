# 🩺 ssoo-us diagnosis: referencia completa

Todo sobre `ssoo-us diagnosis`. Para empezar basta con el [README](../README.md).

`ssoo-us diagnosis` revisa la construcción **a mano** de una máquina virtual con
cloud-init, siguiendo el manual (sección 5.4), y le dice qué falla, por qué,
cómo arreglarlo y en qué sección del manual se explica. Las máquinas creadas con
`ssoo-us provision` (también los nodos del clúster GlusterFS) no lo necesitan;
si las revisa, las reconoce: su disco, sus archivos de cloud-init (los de su
carpeta `cloudinit-<máquina>/`), su RAM, sus vCPU y su orden de `virt-install`
no se comparan con el manual, y si hay que rehacer una, le da la orden de
`provision` con `--limpiar` y sin `--si`, para que confirme antes de eliminar
nada (en un nodo, avisando de que rehace los cuatro). Si, con la máquina
apagada, ve que solo le falta su clave (por ejemplo, porque la ha regenerado),
le da los pasos para añadirla desde la consola, sin volver a crearla. Al revisar una máquina
ya creada (no con `--antes`), además, lo dice en la cabecera.

**Solo lee.** No cambia ningún archivo, no arranca ni apaga máquinas, no toca
silos ni redes y no muestra nunca su clave privada.

### ▶️ Cómo se usa

**Desde cualquier directorio:**

```bash
ssoo-us diagnosis server1
```

Qué directorio revisa:

- **El directorio en que está**, si es un silo (`$HOME/imagenesMV` u otro que
  haya definido; su directorio personal no cuenta) o tiene archivos de
  cloud-init (`user-data`, `meta-data`, `network-config`, también con el
  nombre mal escrito). Si tiene esos archivos pero no es un silo, se lo dice:
  es un fallo de la construcción.
- **Si no, su silo**, y se lo dice en la cabecera («Se revisa ~/imagenesMV…»).
  Su silo es, por orden: el que contiene el directorio en que está, el que se
  llama `SU_USUARIO-imagenesMV`, `$HOME/imagenesMV` o el único que tenga en su
  directorio personal. Las órdenes de las soluciones son para ejecutarlas en
  él: la cabecera le dice el `cd` que tiene que hacer antes.
- **Si no tiene ningún silo**, le avisa en la cabecera y revisa el directorio
  en que está; el bloque «Directorio y silo» le dice cómo crearlo.

Cambie `server1` por la máquina que quiere revisar (también vale `1` o
`SU_USUARIO-server1`). Si no indica ninguna, se toma del `local-hostname` de su
archivo `meta-data`.

Según la situación, hace una de dos revisiones:

- **Antes de `virt-install`** (la máquina todavía no existe): su silo, su red,
  la imagen base y el disco, los archivos `user-data`, `meta-data` y
  `network-config`, sus claves SSH, que el nombre y la IP estén libres, los
  permisos de su directorio personal y, si ya intentó crear la máquina, qué
  dijo `virt-install`.
- **Con la máquina ya creada**, en cinco bloques:
  1. **Máquina y red:** si está encendida, si está conectada a su red, cómo es
     su red, su IP y si responde en ella (ping y puerto 22).
  2. **Disco:** si falta alguno de los discos conectados (la máquina no
     arrancaría), su formato, su tamaño y la imagen de la que depende y, con la
     máquina apagada, lo que cloud-init dejó escrito en él: el usuario, la clave
     y la red que configuró, y sus errores.
  3. **Claves SSH y acceso:** sus claves y si `ssh` puede entrar, y por qué no.
  4. **Orden de virt-install:** la orden con la que creó la máquina, tal como
     la escribió (la toma de su registro), comparada opción por opción con la
     del manual.
  5. **Archivos de cloud-init:** `user-data`, `meta-data` y `network-config`.

Elige sola: si la máquina existe, la segunda; si no, la primera. Puede forzarla
con `--antes` o con `--acceso`.

Si la máquina está encendida y no puede entrar, le pedirá que la apague
(`virsh shutdown`) y que vuelva a ejecutar la orden: así puede revisar su disco.
Nunca la apaga ella.

```bash
ssoo-us diagnosis server1 --ip 192.168.XXX.YYY   # si la IP no es la de su network-config
ssoo-us diagnosis -h
```

### 🚫 Lo que no revisa

La conexión desde su ordenador hasta el servidor: sus claves y su agente en el
ordenador, `virt-manager` o un bloqueo del servidor por demasiados intentos
fallidos. Si no puede conectarse al servidor, consulte en la FAQ del
manual «Problemas desde su ordenador: conexión al servidor, `virt-manager` y
consola».

`ssoo-us diagnosis` tampoco cuenta nunca como un intento fallido: para
comprobar si puede entrar en su máquina usa solo su clave, nunca una
contraseña.

<a id="resultado"></a>
### 📋 Cómo leer el resultado

Cada comprobación da una de estas respuestas:

| | |
|---|---|
| `OK` | Está bien. |
| `AVISO` | Se aparta del manual o puede dar problemas, pero no impide seguir. |
| `ERROR` | Está mal: hay que arreglarlo. |
| `--` | No se ha podido comprobar, porque falla algo de lo que depende. |

Los avisos y errores llevan, debajo, el efecto, cómo arreglarlo y la sección del
manual. Las soluciones llevan sus nombres reales (su usuario, su máquina, su IP)
y las órdenes completas, cada una en su línea, listas para copiar. Cuando la
única solución es volver a crear la máquina, se dan todos los pasos: eliminarla
con su disco, crear un disco nuevo, la orden de `virt-install` del manual y
olvidar la huella antigua de `ssh`. Algunos llevan también, entre corchetes, el
código del fallo (`[B5]`): indíquelo si pregunta en el chat de dudas.

> 💡 Empiece siempre por el **primer ERROR**: los demás pueden ser consecuencia suya.

Un ejemplo:

```
ARCHIVOS DE CLOUD-INIT
  OK     Existe user-data
  ERROR  user-data tiene comillas curvas (línea 4) [B1]
         Caracteres: U+2018, U+2019; la comilla es «'».
         Cómo arreglarlo: suele pasar al copiar del PDF o de la web. Escriba
         esa parte a mano con nano.
         Manual: sección 5.4.1 (Pasos preliminares)
```

Si la salida le dice «avise al profesor», el problema no es suyo (por ejemplo, un
silo de otro usuario que hace fallar `virt-install` a todos): comuníqueselo a su
profesor tal cual.

| Código de salida | Significado |
|------------------|-------------|
| **0** | Ningún ERROR |
| **1** | Algún ERROR |
| **2** | No se ha podido hacer la revisión (el mensaje dice por qué) |
| **130** | La ha interrumpido con `Ctrl+C` |

El 2 sale si la orden está mal escrita, si no hay conexión con libvirt o si ha
fallado la propia herramienta. En este último caso, avise al profesor con el
mensaje y la orden que usó, y repítala añadiendo `--depurar`: muestra el
detalle del fallo, que también tiene que enviar. Los mismos códigos y la misma
opción valen para `ssoo-us acceso`.
