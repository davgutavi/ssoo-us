#!/usr/bin/env bats
# Tests de aceptación de ssoo-us (no se importan de ci-provision):
# --examen-glusterfs, la infraestructura de los controles. Con el entorno de
# ci-provision.bats y el virsh de mocks-ssoo-us.

setup() {
    load 'helpers'
    load 'bats/bats-support/load'
    load 'bats/bats-assert/load'
    preparar_entorno
    export PATH="$ACEPTACION_DIR/mocks-ssoo-us:$PATH"
}

# Ficheros cloud-init, fichas, discos y órdenes de virt-install que ha dejado una
# orden, sin lo que cambia en cada ejecución (si ya había una base, la nueva se
# construye en gluster-base.nueva.qcow2 y luego pasa a gluster-base.qcow2)
huella() {
    ( cd "$SILO" && ls && cat cloudinit-*/* ) | grep -v "instance-id"
    grep "^virt-install" "$MOCK_STATE/log" | sed 's/gluster-base\.nueva\.qcow2/gluster-base.qcow2/'
}

@test "ssoo-us --examen-glusterfs: cuatro nodos con siete discos, tres formateados" {
    run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_success
    assert_output --partial "Infraestructura GlusterFS creada (--examen-glusterfs)"
    assert_output --partial "vdb..vdh (7 × 40G) en cada nodo"
    assert_output --partial "vdb, vdc y vdd en xfs, montados en /gluster1 /gluster2 /gluster3; vde..vdh sin formatear"
    local n u linea ip=10
    for n in server1 server2 server3 server4; do
        dominio_existe "${USUARIO}-$n"
        linea="$(grep "^virt-install.*--name ${USUARIO}-$n " "$MOCK_STATE/log")"
        [ "$(grep -o -- '--disk path=' <<< "$linea" | wc -l | tr -d ' ')" -eq 8 ]
        [ "$(grep -oE -- '--disk path=[^ ]*,discard=unmap,detect_zeroes=unmap( |$)' <<< "$linea" | wc -l | tr -d ' ')" -eq 8 ]
        for u in vdb vdc vdd vde vdf vdg vdh; do
            [ -e "$SILO/$n-$u.qcow2" ]
        done
        grep -q "device: /dev/vdd" "$SILO/cloudinit-${USUARIO}-$n/cip-user.yaml"
        run grep -c "/dev/vde" "$SILO/cloudinit-${USUARIO}-$n/cip-user.yaml"
        assert_output "0"
        grep -q "192.168.7.$ip/24" "$SILO/cloudinit-${USUARIO}-$n/cip-net.yaml"
        grep -qF "vdb..vdh (7 × 40G)" "$SILO/$n-ficha.txt"
        ip=$((ip + 1))
    done
}

@test "ssoo-us --examen-glusterfs: tras el reinicio final los deja apagados, con la instantánea estado_inicial" {
    run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_success
    assert_output --partial "Estado       : apagados, cada uno con la instantánea estado_inicial (recién creado)"
    assert_output --partial "for n in server1 server2 server3 server4; do virsh start ${USUARIO}-\$n; done"
    assert_output --partial "do virsh snapshot-revert ${USUARIO}-\$n estado_inicial; done"
    refute_output --partial "virsh destroy"
    refute_output --partial "AVISO"
    local n d ultimo_start instantanea
    for n in server1 server2 server3 server4; do
        d="$MOCK_STATE/dominios/${USUARIO}-$n"
        assert_equal "$(cat "$d/estado")" "shut off"
        # Tomada con la máquina apagada, y después del reinicio en frío
        assert_equal "$(cat "$d/instantanea-estado_inicial")" "shut off"
        ultimo_start="$(grep -n "^virsh start ${USUARIO}-$n\$" "$MOCK_STATE/log" | tail -1 | cut -d: -f1)"
        instantanea="$(grep -n "^virsh snapshot-create-as ${USUARIO}-$n estado_inicial " "$MOCK_STATE/log" | cut -d: -f1)"
        [ -n "$ultimo_start" ] && [ "$instantanea" -gt "$ultimo_start" ]
        grep -q "^virsh snapshot-create-as ${USUARIO}-$n estado_inicial .* --atomic\$" "$MOCK_STATE/log"
        grep -qF "snapshot-revert ${USUARIO}-\$n estado_inicial" "$SILO/$n-ficha.txt"
        grep -qF "Estado       : apagados" "$SILO/$n-ficha.txt"
    done
    # Repetirla elimina también las instantáneas (undefine --snapshots-metadata)
    run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_success
    assert_output --partial "dominio ${USUARIO}-server1 eliminado"
    assert_equal "$(grep -c "snapshot-create-as" "$MOCK_STATE/log")" 8
}

@test "ssoo-us --examen-glusterfs: server4 lleva además Podman, los demás nodos y la base no" {
    run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_success
    assert_output --partial "Podman       : instalado en server4"
    local n u
    for n in server1 server2 server3 server4 gluster-base; do
        u="$SILO/cloudinit-${USUARIO}-$n/cip-user.yaml"
        if [ "$n" = server4 ]; then
            grep -qx "package_update: true" "$u"
            grep -qx "  - podman" "$u"
            # Y el resto del nodo, igual que los demás
            grep -qx "manage_etc_hosts: false" "$u"
            grep -q "device: /dev/vdd" "$u"
        else
            run grep -c "podman" "$u"
            assert_output "0"
        fi
    done
    grep -qF "Podman       : instalado en server4" "$SILO/server4-ficha.txt"
    grep -qF "Podman       : instalado en server4" "$SILO/server1-ficha.txt"
    # La orden larga no lo instala ni lo menciona
    run bash "$SCRIPT" --si --limpiar --gluster-cluster --discos-nodo 7 </dev/null
    assert_success
    refute_output --partial "Podman"
    run grep -c "podman" "$SILO/cloudinit-${USUARIO}-server4/cip-user.yaml"
    assert_output "0"
}

@test "ssoo-us --examen-glusterfs y cloud-init falla en server4: no da Podman por instalado" {
    MOCK_CI_RESULT_DE="${USUARIO}-server4:error" run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_failure 72
    assert_output --partial "ERROR [72] La orden ha terminado, pero no consta que esta máquina haya quedado bien configurada:"
    assert_output --partial "  ${USUARIO}-server4: cloud-init ha terminado con errores"
    assert_output --partial "cloud-init informa de errores"
    refute_output --partial "Podman       : instalado"
    assert_output --partial "Podman       : en server4, sin confirmar (no consta que cloud-init haya terminado"
    assert_output --partial "compruébelo dentro con: podman --version"
}

@test "ssoo-us --examen-glusterfs y no se puede consultar cloud-init en server4: no lo da por terminado" {
    # A una máquina suelta o a un nodo sin apt se les daría por terminados
    # («responde tras... se da por terminado»); a server4 (apt), no
    export CI_PROVISION_WAIT_TIMEOUT=8
    MOCK_EXEC_UNSUPPORTED_DE="${USUARIO}-server4" run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_failure 72
    assert_output --partial "  ${USUARIO}-server4: no ha terminado de configurarse en 8s"
    assert_output --partial "${USUARIO}-server1 operativa tras"
    refute_output --partial "se da por terminado"
    assert_output --partial "AVISO: no ha(n) terminado en 8s: ${USUARIO}-server4"
    assert_output --partial "Podman       : en server4, sin confirmar"
    # Sin reinicio en frío ni instantánea: sigue encendido
    run grep -c "^virsh shutdown ${USUARIO}-server4" "$MOCK_STATE/log"
    assert_output "0"
    [ ! -e "$MOCK_STATE/dominios/${USUARIO}-server4/instantanea-estado_inicial" ]
    [ -e "$MOCK_STATE/dominios/${USUARIO}-server1/instantanea-estado_inicial" ]
}

@test "ssoo-us --examen-glusterfs y un nodo no se apaga: sigue con los demás y dice cómo tomarla" {
    export CI_PROVISION_SHUTDOWN_TIMEOUT=2
    # server3 se apaga en el reinicio en frío, pero no en el apagado final
    MOCK_SHUTDOWN_NUNCA_DESDE="${USUARIO}-server3:2" run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_failure 72
    assert_output --partial "  ${USUARIO}-server3: encendida y sin la instantánea estado_inicial"
    assert_output --partial "AVISO: ${USUARIO}-server3 no se ha apagado en 2s: sigue encendida y sin la instantánea."
    assert_output --partial "virsh snapshot-create-as ${USUARIO}-server3 estado_inicial --atomic"
    assert_output --partial "OJO: encendida y sin la instantánea estado_inicial"
    assert_output --partial "Estado       : 3 de los 4 nodos, apagados y con la instantánea estado_inicial; los"
    # La orden de revertir, solo con los que la tienen; y cómo tenerla en todos
    assert_output --partial "for n in server1 server2 server4; do virsh snapshot-revert"
    assert_output --partial "Para tenerla en todos, lo más seguro es repetir la orden"
    [ ! -e "$MOCK_STATE/dominios/${USUARIO}-server3/instantanea-estado_inicial" ]
    [ -e "$MOCK_STATE/dominios/${USUARIO}-server4/instantanea-estado_inicial" ]
}

@test "ssoo-us --examen-glusterfs y un nodo no se apaga en el reinicio en frío: encendido, sin instantánea y fuera de la orden de revertir" {
    export CI_PROVISION_SHUTDOWN_TIMEOUT=2
    MOCK_SHUTDOWN_NUNCA_DESDE="${USUARIO}-server3:1" run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_failure 72
    assert_output --partial "  ${USUARIO}-server3: encendida y sin la instantánea estado_inicial"
    assert_output --partial "${USUARIO}-server3"
    assert_output --partial "OJO: encendida y sin la instantánea estado_inicial"
    assert_output --partial "for n in server1 server2 server4; do virsh snapshot-revert"
    refute_output --regexp "snapshot-revert ${USUARIO}-server3"
    assert_equal "$(grep -c "snapshot-create-as ${USUARIO}-server3 " "$MOCK_STATE/log")" 0
    assert_equal "$(cat "$MOCK_STATE/dominios/${USUARIO}-server3/estado")" "running"
}

@test "ssoo-us --examen-glusterfs y un nodo no responde tras el arranque final: lo vuelve a arrancar y termina bien" {
    export CI_PROVISION_WAIT_TIMEOUT=6
    MOCK_NO_RESPONDE_HASTA="${USUARIO}-server3:2" run bash "$SCRIPT" --examen-glusterfs --si </dev/null
    assert_success
    assert_output --partial "AVISO: ${USUARIO}-server3 no responde 6s después de arrancarla: se apaga a la fuerza y se"
    assert_output --partial "✔ ${USUARIO}-server3 reiniciada con su configuración definitiva."
    refute_output --partial "no han vuelto a responder"
    for n in 1 2 3 4; do
        [ -e "$MOCK_STATE/dominios/${USUARIO}-server$n/instantanea-estado_inicial" ]
    done
    # Solo ese, y una vez
    assert_equal "$(grep "^virsh destroy" "$MOCK_STATE/log")" "virsh destroy ${USUARIO}-server3"
    assert_equal "$(llamadas "^virsh start ${USUARIO}-server3\$")" 2
    assert_equal "$(llamadas "^virsh start ${USUARIO}-server1\$")" 1
    # Lo que ayuda a saber la causa, en el registro
    grep -q "${USUARIO}-server3 no responde.*cpu.time=41000000000" "$HOME/.cache/ssoo-us/provision.log"
}

@test "ssoo-us --examen-glusterfs y un nodo no responde ni al volver a arrancarlo: error 72, tras un solo intento" {
    export CI_PROVISION_WAIT_TIMEOUT=6
    MOCK_NO_RESPONDE_HASTA="${USUARIO}-server3:99" run bash "$SCRIPT" --examen-glusterfs --si </dev/null
    assert_failure 72
    assert_output --partial "AVISO: no han vuelto a responder en 6s: ${USUARIO}-server3"
    assert_output --partial "  ${USUARIO}-server3: encendida y sin la instantánea estado_inicial"
    assert_equal "$(llamadas "^virsh destroy")" 1
    assert_equal "$(llamadas "^virsh start ${USUARIO}-server3\$")" 2
    [ ! -e "$MOCK_STATE/dominios/${USUARIO}-server3/instantanea-estado_inicial" ]
    [ -e "$MOCK_STATE/dominios/${USUARIO}-server4/instantanea-estado_inicial" ]
}

@test "ssoo-us --examen-glusterfs y virsh no contesta al volver a arrancar el nodo que no responde: los demás quedan con su instantánea" {
    export CI_PROVISION_WAIT_TIMEOUT=6 CI_PROVISION_VIRSH_TIMEOUT=3
    export MOCK_CUELGA="destroy" MOCK_CUELGA_DE="${USUARIO}-server3"
    MOCK_NO_RESPONDE_HASTA="${USUARIO}-server3:2" run bash "$SCRIPT" --examen-glusterfs --si </dev/null
    assert_failure 72
    assert_output --partial "AVISO: no han vuelto a responder en 6s: ${USUARIO}-server3"
    assert_output --partial "  ${USUARIO}-server3: encendida y sin la instantánea estado_inicial"
    for n in 1 2 4; do
        [ -e "$MOCK_STATE/dominios/${USUARIO}-server$n/instantanea-estado_inicial" ]
    done
    grep -q "${USUARIO}-server3: libvirt no ha contestado en 3 s a «virsh destroy»" "$HOME/.cache/ssoo-us/provision.log"
}

@test "ssoo-us --examen-glusterfs y virsh no da el estado del nodo que no responde: lo vuelve a arrancar igual" {
    export CI_PROVISION_WAIT_TIMEOUT=6 CI_PROVISION_VIRSH_TIMEOUT=3 MOCK_CUELGA="domstats"
    MOCK_NO_RESPONDE_HASTA="${USUARIO}-server3:2" run bash "$SCRIPT" --examen-glusterfs --si </dev/null
    assert_success
    assert_output --partial "✔ ${USUARIO}-server3 reiniciada con su configuración definitiva."
    [ -e "$MOCK_STATE/dominios/${USUARIO}-server3/instantanea-estado_inicial" ]
}

@test "ssoo-us --examen-glusterfs y los nodos se apagan tras el arranque final: sin instantánea, y lo dice" {
    MOCK_SE_APAGA_AL_ARRANCAR=1 run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure 72
    assert_output --partial "ERROR [72] La orden ha terminado, pero no consta que estas máquinas hayan quedado bien configuradas:"
    assert_output --partial "Estado       : ningún nodo tiene la instantánea estado_inicial (mire la nota de cada uno)"
    assert_output --partial "; sin la instantánea estado_inicial"
    assert_output --partial "Para tenerla en todos, lo más seguro es repetir la orden"
    assert_output --partial "provision --si --examen-glusterfs"
    refute_output --partial "snapshot-revert"
    run grep -c "snapshot-create-as" "$MOCK_STATE/log"
    assert_output "0"
}

@test "ssoo-us --examen-glusterfs con la ISO de cloud-init en la definición persistente: la quita antes, o no toma la instantánea" {
    # Si se expulsa, instantánea
    MOCK_ISO_PERSISTENTE=1 run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_success
    assert_output --partial "Estado       : apagados, cada uno con la instantánea estado_inicial (recién creado)"
    # También si no sale al terminar cloud-init, pero sí al volver a intentarlo, ya apagada
    MOCK_ISO_PERSISTENTE=1 MOCK_EJECT_CONFIG_FALLA_PRIMERA=1 run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_success
    assert_output --partial "AVISO: no se ha podido expulsar el medio de cloud-init de ${USUARIO}-server1"
    assert_output --partial "Estado       : apagados, cada uno con la instantánea estado_inicial (recién creado)"
    # Si no, ninguna: al revertirla fallaría
    MOCK_ISO_PERSISTENTE=1 MOCK_EJECT_NUNCA=1 run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure 72
    assert_output --partial "pero no se toma su instantánea: sigue enganchada la"
    assert_output --partial "virsh change-media ${USUARIO}-server1 sda --eject --config"
    assert_output --partial "OJO: apagada, pero sin la instantánea estado_inicial"
    assert_output --partial "Estado       : ningún nodo tiene la instantánea estado_inicial"
    [ ! -e "$MOCK_STATE/dominios/${USUARIO}-server1/instantanea-estado_inicial" ]
}

@test "ssoo-us --examen-glusterfs y falla la instantánea: avisa, quedan apagados y no da la orden de revertir" {
    MOCK_FALLA="snapshot-create-as" run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_failure 72
    assert_output --partial "  ${USUARIO}-server1: apagada, pero sin la instantánea estado_inicial"
    assert_output --partial "está apagada, pero no se ha podido tomar su instantánea:"
    assert_output --partial "snapshot-create-as ha fallado (simulado)"
    assert_output --partial "OJO: apagada, pero sin la instantánea estado_inicial"
    assert_output --partial "Estado       : ningún nodo tiene la instantánea estado_inicial"
    assert_output --partial "do virsh start ${USUARIO}-"
    refute_output --partial "snapshot-revert"
    assert_equal "$(cat "$MOCK_STATE/dominios/${USUARIO}-server1/estado")" "shut off"
}

@test "ssoo-us --examen-glusterfs crea lo mismo que --limpiar --gluster-cluster --discos-nodo 7" {
    run bash "$SCRIPT" --no-ficha --examen-glusterfs </dev/null
    assert_success
    huella > "$BATS_TEST_TMPDIR/corta"
    rm "$MOCK_STATE/log"
    # La larga, además, sustituye a lo que ha creado la corta
    run bash "$SCRIPT" --no-ficha --si --limpiar --gluster-cluster --discos-nodo 7 </dev/null
    assert_success
    assert_output --partial "--limpiar: se van a eliminar estos elementos (y solo estos):"
    refute_output --partial "se pierde todo"
    refute_output --partial "--examen-glusterfs"
    huella > "$BATS_TEST_TMPDIR/larga"
    # La larga no cambia: encendidos y sin instantánea
    refute_output --partial "estado_inicial"
    run grep -c "snapshot-create-as" "$MOCK_STATE/log"
    assert_output "0"
    assert_equal "$(cat "$MOCK_STATE/dominios/${USUARIO}-server1/estado")" "running"
    [ -s "$BATS_TEST_TMPDIR/corta" ]
    # Lo único distinto: Podman en server4
    run bash -c "diff '$BATS_TEST_TMPDIR/corta' '$BATS_TEST_TMPDIR/larga' | grep '^[<>]'"
    assert_output "$(printf '< package_update: true\n< packages:\n<   - podman\n> package_update: false')"
    run grep -c "podman" "$SILO/cloudinit-${USUARIO}-server4/cip-user.yaml"
    assert_output "0"
}

@test "ssoo-us --examen-glusterfs con un clúster anterior: pregunta, avisa y lo rehace" {
    run bash "$SCRIPT" --gluster-cluster
    assert_success
    # Sin terminal ni --si no elimina nada
    run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_failure 23
    dominio_existe "${USUARIO}-server1"
    # Si dice que no, todo sigue igual
    run con_terminal "¿Eliminar estos elementos?" n bash "$SCRIPT" --examen-glusterfs
    assert_success
    assert_output --partial "No se ha creado nada: sus máquinas siguen como estaban."
    refute_output --partial "Use otro nombre"
    dominio_existe "${USUARIO}-server4"
    [ ! -e "$SILO/server1-vde.qcow2" ]
    # Si dice que sí, se rehace
    run con_terminal "¿Eliminar estos elementos?" s bash "$SCRIPT" --examen-glusterfs
    assert_success
    assert_output --partial "--examen-glusterfs: se van a eliminar estos elementos (y solo estos):"
    assert_output --partial "OJO: se pierde todo lo que haya hecho en esas máquinas"
    assert_output --partial "disco $SILO/gluster-base.qcow2 eliminado"
    [ -e "$SILO/server1-vde.qcow2" ]
    # Y --eliminar se lleva los siete discos de cada uno
    run bash "$SCRIPT" --si --eliminar server1 server2 server3 server4 gluster-base </dev/null
    assert_success
    run find "$SILO" -name "server*" -o -name "gluster-base*"
    assert_output ""
}

@test "ssoo-us --dry-run --examen-glusterfs: no toca nada y enseña los siete discos" {
    run bash "$SCRIPT" --gluster-cluster
    assert_success
    run bash "$SCRIPT" --dry-run --examen-glusterfs </dev/null
    assert_success
    assert_output --partial "--examen-glusterfs: se van a eliminar"
    assert_output --partial "(--dry-run: no se elimina nada)"
    assert_output --partial "Fase 2: 4 nodos, cada uno con 7 discos extra de 40G"
    assert_output --partial "server1-vdh.qcow2"
    assert_output --partial "Después se apagarían y se tomaría de cada uno la instantánea estado_inicial"
    assert_output --partial "server4, además, instala Podman al crearse (apt install podman)."
    # La orden larga, no
    run bash "$SCRIPT" --dry-run --limpiar --gluster-cluster --discos-nodo 7 </dev/null
    assert_success
    refute_output --partial "odman"
    dominio_existe "${USUARIO}-server1"
    [ ! -e "$SILO/server1-vde.qcow2" ]
}

@test "ssoo-us --examen-glusterfs con nodos a mano de otros discos: dice cómo eliminarlos, y así funciona" {
    qemu-img create -q -f qcow2 "$SILO/gluster-base.qcow2" 40G
    qemu-img create -q -f qcow2 -F qcow2 -b "$SILO/gluster-base.qcow2" "$SILO/nodo-uno.qcow2"
    definir_dominio "${USUARIO}-server1" "shut off" "$SILO/nodo-uno.qcow2"
    run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure 21
    assert_output --partial "gluster-base.qcow2: es la imagen base de nodo-uno.qcow2, que se conserva"
    assert_output --partial "provision --eliminar MAQUINA [MAQUINA...]"
    refute_output --partial "Elija otro nombre"
    refute_output --partial "con rm"
    dominio_existe "${USUARIO}-server1"
    run bash "$SCRIPT" --si --eliminar server1 </dev/null
    assert_success
    run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_success
}

@test "ssoo-us --examen-glusterfs con el DHCP en las .10 a .13: propone la orden con --ip-inicial, y vale" {
    quitar_red "${USUARIO}-red"
    definir_red "${USUARIO}-red" 192.168.7.1 255.255.255.0 192.168.7.2 192.168.7.99
    run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_failure 42
    assert_output --partial "provision --examen-glusterfs --ip-inicial 100"
    run bash "$SCRIPT" --dry-run --examen-glusterfs --ip-inicial 100 </dev/null
    assert_success
}

@test "ssoo-us --examen-glusterfs y un nodo se apaga: propone repetir la orden, sin --limpiar ni --base" {
    export CI_PROVISION_WAIT_TIMEOUT=60
    local estado="$MOCK_STATE/dominios/${USUARIO}-server4/estado"
    ( for _ in $(seq 600); do
          if [[ -s "$estado" ]]; then sleep 1; echo "shut off" > "$estado"; exit 0; fi
          sleep 0.1
      done ) >/dev/null 2>&1 3>&- &
    MOCK_CI_RUNNING=4 run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_failure 72
    assert_output --partial "  ${USUARIO}-server4: se ha apagado antes de terminar de configurarse"
    assert_output --partial "${USUARIO}-server4 se ha apagado tras"
    assert_output --partial "Lo más seguro es repetir la orden. OJO: elimina y vuelve a crear"
    refute_output --partial "--limpiar"
    refute_output --partial "--base"
}

@test "ssoo-us --examen-glusterfs con --prefijo y --red: la orden que propone los conserva" {
    definir_red "otra-red" 192.168.9.1 255.255.255.0 192.168.9.2 192.168.9.99
    run bash "$SCRIPT" --prefijo demo --red otra-red --examen-glusterfs </dev/null
    assert_failure 42
    assert_output --partial "provision --prefijo demo --red otra-red --examen-glusterfs --ip-inicial 100"
}

@test "ssoo-us --examen-glusterfs y un nodo a mano encendido en su IP: dice cómo eliminarlo, no otra IP" {
    echo "192.168.7.11" > "$MOCK_STATE/ping_responde"
    run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure 42
    assert_output --partial "Algo responde ya en la IP '192.168.7.11', que es la de '${USUARIO}-server2'"
    assert_output --partial "provision --eliminar MAQUINA [MAQUINA...]"
    refute_output --partial "--ip-inicial"
    # Con la orden larga, como siempre
    run bash "$SCRIPT" --si --limpiar --gluster-cluster --discos-nodo 7 </dev/null
    assert_failure 42
    assert_output --partial "--gluster-cluster --ip-inicial"
}

@test "ssoo-us --examen-glusterfs y una server1 con los discos fuera del silo: no la toca ni propone otro nombre" {
    qemu-img create -q -f qcow2 "$BATS_TEST_TMPDIR/fuera.qcow2" 1G
    definir_dominio "${USUARIO}-server1" "shut off" "$BATS_TEST_TMPDIR/fuera.qcow2"
    run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure 21
    assert_output --partial "avise a su profesor"
    refute_output --partial "Elija otro nombre"
    dominio_existe "${USUARIO}-server1"
    [ -e "$BATS_TEST_TMPDIR/fuera.qcow2" ]
}

@test "ssoo-us --examen-glusterfs con copias de otro prefijo: el remedio lo dice, y funciona" {
    run bash "$SCRIPT" --gluster-cluster
    assert_success
    run bash "$SCRIPT" --prefijo demo --ip-inicial 30 --gluster-cluster --base gluster-base.qcow2
    assert_success
    run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure 21
    assert_output --partial "cámbielo en esas dos órdenes"
    refute_output --partial "con rm"
    run bash "$SCRIPT" --si --prefijo demo --eliminar server1 server2 server3 server4 </dev/null
    assert_success
    run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_success
    # Y con el prefijo en la orden, también en lo que propone
    qemu-img create -q -f qcow2 "$SILO/demo-gluster-base.qcow2" 40G
    qemu-img create -q -f qcow2 -F qcow2 -b "$SILO/demo-gluster-base.qcow2" "$SILO/suelto.qcow2"
    run bash "$SCRIPT" --si --prefijo demo --ip-inicial 30 --examen-glusterfs </dev/null
    assert_failure 21
    assert_output --partial "provision --prefijo demo --eliminar MAQUINA"
}

@test "ssoo-us --examen-glusterfs y falla un nodo: dice que lo anterior ya se eliminó y que repita la orden" {
    # Sin nada anterior, el mensaje de siempre
    MOCK_VIRT_INSTALL_FALLA_EN=3 run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_failure
    assert_output --partial "al repetir la orden se elimina y se vuelve a construir"
    refute_output --partial "--base"
    assert_output --partial "(nada que existiera antes de ejecutar el script se ha tocado)"
    # Con la base de antes, ya no es verdad
    rm "$MOCK_STATE/virt_install_n"
    MOCK_VIRT_INSTALL_FALLA_EN=3 run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure
    assert_output --partial "disco $SILO/gluster-base.qcow2 eliminado"
    refute_output --partial "OJO: se pierde"
    assert_output --partial "ya se ha eliminado lo que existía antes (no se recupera):"
    assert_output --partial "Repita la orden para crearlo de nuevo, desde cero."
    refute_output --partial "nada que existiera antes"
}

# Lo que hay en el silo y en libvirt, para ver que no ha cambiado. Sin la
# carpeta cloud-init de la base, que se rehace siempre (su dominio ya no existe)
estado_previo() {
    ( cd "$SILO" && ls -l --time-style=+%s 2>/dev/null || ls -lT ) |
        grep -v -e "^total" -e "cloudinit-.*gluster-base"
    ls "$MOCK_STATE/dominios" "$MOCK_STATE"/dominios/*/
}

@test "ssoo-us --examen-glusterfs repetido y la base no termina: conserva los nodos y la base de antes" {
    run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_success
    local antes
    antes="$(estado_previo)"
    export CI_PROVISION_WAIT_TIMEOUT=3
    MOCK_CI_RUNNING=100000 run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure 70
    assert_output --partial "No se ha podido confirmar que cloud-init haya terminado en '${USUARIO}-gluster-base' en 3s"
    refute_output --partial "dominio ${USUARIO}-server1 eliminado"
    assert_output --partial "(nada que existiera antes de ejecutar el script se ha tocado)"
    refute_output --partial "ya se ha eliminado"
    [ "$(estado_previo)" = "$antes" ]
    [ -e "$MOCK_STATE/dominios/${USUARIO}-server1/instantanea-estado_inicial" ]
}

@test "ssoo-us --examen-glusterfs repetido y Ctrl+C al crear la base: conserva los nodos de antes" {
    run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_success
    local antes
    antes="$(estado_previo)"
    MOCK_SENAL="virt-install:INT" run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure 130
    assert_output --partial "(nada que existiera antes de ejecutar el script se ha tocado)"
    [ "$(estado_previo)" = "$antes" ]
}

@test "ssoo-us --examen-glusterfs repetido: elimina lo de antes con la base nueva ya lista" {
    run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_success
    : > "$MOCK_STATE/log"
    run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_success
    assert_output --partial "se eliminan cuando la base nueva esté lista"
    # La base se construye antes de eliminar nada
    local base nodo
    base="$(grep -n "^virt-install.*--name ${USUARIO}-gluster-base " "$MOCK_STATE/log" | cut -d: -f1)"
    nodo="$(grep -n "^virsh undefine ${USUARIO}-server1 " "$MOCK_STATE/log" | head -1 | cut -d: -f1)"
    [ -n "$base" ] && [ -n "$nodo" ] && [ "$base" -lt "$nodo" ]
    # Y queda donde estaba, con los nodos sobre ella
    [ -e "$SILO/gluster-base.qcow2" ]
    run ls "$SILO"
    refute_output --partial "nueva"
    run qemu-img info "$SILO/server1.qcow2"
    assert_output --partial "backing file: gluster-base.qcow2"
}

@test "ssoo-us --examen-glusterfs repetido y falla al eliminar lo de antes: conserva la base nueva y dice qué eliminó" {
    run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_success
    MOCK_FALLA="undefine" MOCK_FALLA_DE="${USUARIO}-server2" \
        run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure 21
    # La base nueva ya estaba terminada: no se deshace
    [ -e "$SILO/gluster-base.nueva.qcow2" ]
    assert_output --partial "la imagen base gluster-base.nueva.qcow2 ya estaba terminada y se conserva"
    # Dice qué se ha eliminado y qué sigue
    assert_output --partial "ya se ha eliminado lo que existía antes (no se recupera):"
    assert_output --partial "    dominio ${USUARIO}-server1"
    refute_output --partial "    dominio ${USUARIO}-server2"
    assert_output --partial "Lo demás que existía antes sigue como estaba."
    dominio_existe "${USUARIO}-server3"
    [ -e "$SILO/gluster-base.qcow2" ]
}

@test "ssoo-us --examen-glusterfs repetido y Ctrl+C al empezar a eliminar lo de antes: no dice que lo haya eliminado" {
    run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_success
    MOCK_SENAL="destroy:INT" run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure 130
    refute_output --partial "ya se ha eliminado"
    dominio_existe "${USUARIO}-server1"
    [ -e "$SILO/gluster-base.nueva.qcow2" ]
}

@test "ssoo-us --examen-glusterfs tras un error 71, y la base no termina: dice que solo eliminó la base que falló" {
    run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_success
    MOCK_CI_RESULT_DE="${USUARIO}-gluster-base:error" run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure 71
    CI_PROVISION_WAIT_TIMEOUT=3 MOCK_CI_RUNNING=100000 \
        run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_failure 70
    assert_output --partial "    dominio ${USUARIO}-gluster-base"
    assert_output --partial "    disco $SILO/gluster-base.nueva.qcow2"
    refute_output --partial "    dominio ${USUARIO}-server1"
    assert_output --partial "(menos estos, que se eliminan al empezar: $USUARIO-gluster-base, gluster-base.nueva.qcow2)"
    assert_output --partial "solo se ha eliminado lo que estorbaba para construir la imagen base:"
    refute_output --partial "no se recupera"
    assert_output --partial "Lo demás que existía antes sigue como estaba."
    dominio_existe "${USUARIO}-server1"
}

@test "ssoo-us --gluster-cluster con un disco provisional de la base que sobra: error 21, y con --limpiar lo elimina" {
    run bash "$SCRIPT" --gluster-cluster --no-wait </dev/null
    assert_success
    # Lo que queda si la orden anterior se cortó sin poder deshacer (kill -9)
    qemu-img create -f qcow2 "$SILO/gluster-base.nueva.qcow2" 1G >/dev/null
    run bash "$SCRIPT" --gluster-cluster --no-wait </dev/null
    assert_failure 21
    assert_output --partial "disco    $SILO/gluster-base.nueva.qcow2"
    run bash "$SCRIPT" --si --limpiar --gluster-cluster --no-wait </dev/null
    assert_success
    assert_output --partial "disco $SILO/gluster-base.nueva.qcow2 eliminado"
    [ -e "$SILO/gluster-base.qcow2" ]
    [ ! -e "$SILO/gluster-base.nueva.qcow2" ]
}

@test "ssoo-us --examen-glusterfs con los nodos y su instantánea: recuerda que basta revertirla" {
    run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_success
    refute_output --partial "basta revertir"
    run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_success
    assert_output --partial "basta revertir la instantánea estado_inicial"
    assert_output --partial "for n in server1 server2 server3 server4; do virsh snapshot-revert ${USUARIO}-\$n estado_inicial; done"
    assert_output --partial "for n in server1 server2 server3 server4; do virsh start ${USUARIO}-\$n; done"
    # Si a uno le falta, no
    rm "$MOCK_STATE/dominios/${USUARIO}-server3/instantanea-estado_inicial"
    run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_success
    refute_output --partial "basta revertir"
}

@test "ssoo-us --examen-glusterfs y falla cloud-init en la base: error 71, y repetir la misma orden la rehace" {
    MOCK_CI_RESULT=error run bash "$SCRIPT" --examen-glusterfs </dev/null
    assert_failure 71
    assert_output --partial "Cuando termine, repita el comando, o elimínela usted:"
    refute_output --partial "--limpiar"
    run bash "$SCRIPT" --si --examen-glusterfs </dev/null
    assert_success
}

@test "ssoo-us --examen-glusterfs --eliminar server1: dice que no se combinan, y no elimina nada" {
    run bash "$SCRIPT" server1
    assert_success
    run bash "$SCRIPT" --si --examen-glusterfs --eliminar server1 </dev/null
    assert_failure 10
    assert_output --partial "--examen-glusterfs no se combina con --eliminar."
    dominio_existe "${USUARIO}-server1"
}

@test "ssoo-us --gluster-cluster elimina la definición de la imagen base aunque tenga estado guardado" {
    MOCK_ESTADO_GUARDADO="${USUARIO}-gluster-base" run bash "$SCRIPT" --gluster-cluster </dev/null
    assert_success
    refute_output --partial "Traceback"
    ! dominio_existe "${USUARIO}-gluster-base" || false
    dominio_existe "${USUARIO}-server4"
}
