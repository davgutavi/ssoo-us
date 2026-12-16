#!/usr/bin/env bats
# Tests de aceptación de ssoo-us (no se importan de ci-provision): si la creación
# se interrumpe, lo creado se deshace hasta el final aunque llegue otra señal o
# se cierre la terminal; y una consulta a libvirt que no contesta no deja
# provision colgado. Con el entorno de ci-provision.bats y el virsh de
# mocks-ssoo-us.

setup() {
    load 'helpers'
    load 'bats/bats-support/load'
    load 'bats/bats-assert/load'
    preparar_entorno
    export PATH="$ACEPTACION_DIR/mocks-ssoo-us:$PATH"
}

@test "ssoo-us con un segundo Ctrl+C mientras deshace: lo deshace todo" {
    export MOCK_VIRT_INSTALL_CTRL_C=1 MOCK_SENAL="destroy:INT"
    run bash "$SCRIPT" --extra-disks server1
    assert_failure 130
    assert_output --partial "Interrumpido por el usuario."
    assert_output --partial "Deshaciendo lo que se había creado en esta ejecución (espere a que termine):"
    refute_output --partial "Traceback"
    [ "$(llamadas "SIGINT")" -eq 1 ]
    ! dominio_existe "${USUARIO}-server1" || false
    [ ! -e "$SILO/server1.qcow2" ]
    [ ! -e "$SILO/server1-vdb.qcow2" ]
    [ ! -e "$SILO/cloudinit-${USUARIO}-server1" ]
}

@test "ssoo-us si se cierra la terminal durante la creación: lo deshace igual" {
    mkfifo "$BATS_TEST_TMPDIR/terminal"
    cat "$BATS_TEST_TMPDIR/terminal" > "$BATS_TEST_TMPDIR/salida" &
    echo "$!" > "$BATS_TEST_TMPDIR/lector"
    export MOCK_SENAL="virt-install:HUP" MOCK_SENAL_CIERRA="$BATS_TEST_TMPDIR/lector"
    # La señal llega mientras se crea la máquina (con los discos ya creados)
    # Sin «run», que se quedaría la salida: tiene que ir a la tubería que se cierra
    status=0
    bash "$SCRIPT" --extra-disks server1 > "$BATS_TEST_TMPDIR/terminal" 2>&1 || status=$?
    [ "$status" -eq 130 ]
    [ "$(llamadas "SIGHUP")" -eq 1 ]
    ! dominio_existe "${USUARIO}-server1" || false
    [ ! -e "$SILO/server1.qcow2" ]
    [ ! -e "$SILO/server1-vdb.qcow2" ]
    [ ! -e "$SILO/cloudinit-${USUARIO}-server1" ]
}

@test "ssoo-us --listar si libvirt no contesta: error 38 sin quedarse esperando" {
    export MOCK_CUELGA="list" CI_PROVISION_VIRSH_TIMEOUT=2
    SECONDS=0
    run bash "$SCRIPT" --listar
    assert_failure 38
    (( SECONDS < 15 ))
    assert_output --partial "libvirt no ha contestado en 2 s a «virsh list»"
    refute_output --partial "Traceback"
}

@test "ssoo-us si libvirt deja de contestar mientras deshace: conserva los discos y dice cómo eliminarlo" {
    export MOCK_VIRT_INSTALL_CTRL_C=1 MOCK_CUELGA="destroy" CI_PROVISION_VIRSH_TIMEOUT=2
    SECONDS=0
    run bash "$SCRIPT" --extra-disks server1
    assert_failure 130
    (( SECONDS < 15 ))
    assert_output --partial "libvirt no contesta"
    refute_output --partial "Traceback"
    # La máquina puede seguir definida: sus discos no se borran, y se dice cómo
    # eliminarlo todo cuando libvirt conteste
    [ -e "$SILO/server1.qcow2" ]
    [ -e "$SILO/server1-vdb.qcow2" ]
    [ -e "$SILO/cloudinit-${USUARIO}-server1" ]
    assert_output --partial "se conservan sus discos"
    assert_output --partial "provision --eliminar server1"
}

@test "ssoo-us si libvirt deja de contestar con un nodo mientras deshace: solo se conserva lo de ese nodo" {
    # Falla el virt-install del tercer nodo (el cuarto); al deshacer, server1 se
    # elimina y libvirt deja de contestar con server2. De server3 (anotado antes
    # de lanzar virt-install) ya no se puede saber si llegó a definirse
    export MOCK_VIRT_INSTALL_FALLA_EN=4 MOCK_CUELGA="destroy" MOCK_CUELGA_DE="${USUARIO}-server2"
    export CI_PROVISION_VIRSH_TIMEOUT=2
    run bash "$SCRIPT" --gluster-cluster
    assert_failure
    refute_output --partial "Traceback"
    assert_output --partial "dominio '${USUARIO}-server1' eliminado"
    assert_output --partial "dominio '${USUARIO}-server2': libvirt no contesta"
    assert_output --partial "provision --eliminar server2 server3"$'\n'
    [ ! -e "$SILO/server1.qcow2" ]
    [ ! -e "$SILO/server1-vdb.qcow2" ]
    [ ! -e "$SILO/cloudinit-${USUARIO}-server1" ]
    [ -e "$SILO/server2.qcow2" ]
    [ -e "$SILO/server2-vdb.qcow2" ]
    [ -e "$SILO/cloudinit-${USUARIO}-server2" ]
    [ -e "$SILO/server3.qcow2" ]
}

@test "ssoo-us al deshacer, la máquina es suya aunque lleve además otro medio, como el de cloud-init" {
    # virt-install define la máquina y falla; su definición lleva también la ISO
    # de cloud-init, que no es un disco creado por esta ejecución
    export MOCK_VIRT_INSTALL_FALLA_TARDE=1 MOCK_ISO_PERSISTENTE=1
    run bash "$SCRIPT" --extra-disks server1
    assert_failure
    refute_output --partial "Traceback"
    assert_output --partial "dominio '${USUARIO}-server1' eliminado"
    ! dominio_existe "${USUARIO}-server1" || false
    [ ! -e "$SILO/server1.qcow2" ]
    [ ! -e "$SILO/server1-vdb.qcow2" ]
}

@test "ssoo-us si al deshacer no se puede comprobar de quién es la máquina, o eliminarla, se conservan sus discos" {
    # virt-install define la máquina y falla; al deshacer, domblklist falla
    export MOCK_VIRT_INSTALL_FALLA_TARDE=1 MOCK_FALLA="domblklist"
    run bash "$SCRIPT" server1
    assert_failure
    refute_output --partial "Traceback"
    assert_output --partial "no se ha podido comprobar si es de esta ejecución; no se toca"
    [ "$(llamadas "destroy ${USUARIO}-server1")" -eq 0 ]
    [ "$(llamadas "undefine ${USUARIO}-server1")" -eq 0 ]
    dominio_existe "${USUARIO}-server1"
    [ -e "$SILO/server1.qcow2" ]
    [ -e "$SILO/cloudinit-${USUARIO}-server1" ]
    assert_output --partial "provision --eliminar server1"
    # Si es suya pero undefine falla, sigue definida: tampoco se borran sus discos
    unset MOCK_FALLA MOCK_VIRT_INSTALL_FALLA_TARDE
    run bash "$SCRIPT" --eliminar --si server1
    assert_success
    MOCK_VIRT_INSTALL_FALLA_TARDE=1 MOCK_FALLA="undefine" run bash "$SCRIPT" server1
    assert_failure
    assert_output --partial "dominio '${USUARIO}-server1': no se ha podido eliminar"
    dominio_existe "${USUARIO}-server1"
    [ -e "$SILO/server1.qcow2" ]
    assert_output --partial "provision --eliminar server1"
}

@test "ssoo-us si libvirt deja de contestar durante la espera: conserva la máquina y avisa del medio" {
    export MOCK_CUELGA="domstate qemu-agent-command" CI_PROVISION_VIRSH_TIMEOUT=2
    run bash "$SCRIPT" server1
    assert_failure 38
    assert_output --partial "Lo creado se conserva"
    assert_output --partial "OJO: no se ha expulsado el medio de cloud-init"
    refute_output --partial "Traceback"
    dominio_existe "${USUARIO}-server1"
    [ -e "$SILO/server1.qcow2" ]
}

# salida_cortada_en ORDEN ARGUMENTOS...: lanza provision con la salida hacia una
# tubería; al llegar a ORDEN cierra quien la lee (como un «| head» que ya ha
# terminado) y la deja seguir. Su código, en status; sus errores, en output
salida_cortada_en() {
    local orden="$1" parada="$BATS_TEST_TMPDIR/sigue" lector provision n
    shift
    mkfifo "$BATS_TEST_TMPDIR/tuberia"
    cat "$BATS_TEST_TMPDIR/tuberia" > /dev/null &
    lector=$!
    MOCK_ESPERA="$orden:$parada" bash "$SCRIPT" "$@" \
        > "$BATS_TEST_TMPDIR/tuberia" 2> "$BATS_TEST_TMPDIR/errores" &
    provision=$!
    for (( n = 0; n < 200; n++ )); do
        [[ -e "$parada.llegado" ]] && break
        sleep 0.1
    done
    kill "$lector"
    wait "$lector" || true
    touch "$parada"
    status=0
    wait "$provision" || status=$?
    output="$(cat "$BATS_TEST_TMPDIR/errores")"
}

@test "ssoo-us si se cierra la orden que recibe la salida mientras se crea la máquina: lo deshace y sale con 141" {
    export MOCK_VIRT_INSTALL_ESCRIBE=1
    salida_cortada_en virt-install --extra-disks server1
    [ "$status" -eq 141 ]
    assert_output --partial "Interrumpido: se ha cerrado la orden que recibía la salida del script (un head, un tee…)."
    refute_output --partial "de forma inesperada"
    refute_output --partial "Traceback"
    ! dominio_existe "${USUARIO}-server1" || false
    [ ! -e "$SILO/server1.qcow2" ]
    [ ! -e "$SILO/server1-vdb.qcow2" ]
    [ ! -e "$SILO/cloudinit-${USUARIO}-server1" ]
}

@test "ssoo-us si se cierra la orden que recibe la salida con la máquina ya creada: la conserva y sale con 141" {
    # domuuid es lo último antes de dar la creación por completa
    salida_cortada_en domuuid server1
    [ "$status" -eq 141 ]
    assert_output --partial "Interrumpido: se ha cerrado la orden que recibía la salida del script (un head, un tee…)."
    assert_output --partial "Lo creado se conserva"
    assert_output --partial "OJO: no se ha expulsado el medio de cloud-init"
    refute_output --partial "de forma inesperada"
    refute_output --partial "Traceback"
    dominio_existe "${USUARIO}-server1"
    [ -e "$SILO/server1.qcow2" ]
}

@test "ssoo-us si se cierra la orden que recibe la salida con el medio ya expulsado: no avisa del medio" {
    # «virsh start» es el arranque tras expulsar el medio y apagarla (un «| head»
    # que termina antes del resumen final)
    salida_cortada_en start server1
    [ "$status" -eq 141 ]
    assert_output --partial "Interrumpido: se ha cerrado la orden que recibía la salida del script"
    assert_output --partial "Lo creado se conserva"
    refute_output --partial "OJO: no se ha expulsado el medio"
    dominio_existe "${USUARIO}-server1"
}

@test "ssoo-us --listar con la orden que recibe la salida cerrada: sale con 141 sin más" {
    run bash "$SCRIPT" server1
    assert_success
    # «virsh list» es lo primero que hace --listar
    salida_cortada_en list --listar
    [ "$status" -eq 141 ]
    refute_output --partial "Interrumpido"
    refute_output --partial "Traceback"
    dominio_existe "${USUARIO}-server1"
}

@test "ssoo-us al deshacer, elimina la máquina aunque tenga estado guardado" {
    export MOCK_VIRT_INSTALL_FALLA_TARDE=1 MOCK_ESTADO_GUARDADO="${USUARIO}-server1"
    run bash "$SCRIPT" server1
    assert_failure
    refute_output --partial "Traceback"
    assert_output --partial "dominio '${USUARIO}-server1' eliminado"
    ! dominio_existe "${USUARIO}-server1" || false
    [ ! -e "$SILO/server1.qcow2" ]
}

@test "ssoo-us --limpiar y falla después de eliminar: no dice que no se ha tocado nada" {
    run bash "$SCRIPT" server1
    assert_success
    MOCK_VIRT_INSTALL_FALLA_EN=2 run bash "$SCRIPT" --si --limpiar server1
    assert_failure
    assert_output --partial "dominio ${USUARIO}-server1 eliminado"
    assert_output --partial "ya se ha eliminado lo que existía antes (no se recupera):"
    assert_output --partial "    dominio ${USUARIO}-server1"
    assert_output --partial "    disco $SILO/server1.qcow2"
    assert_output --partial "Repita la orden para crearlo de nuevo, desde cero."
    refute_output --partial "nada que existiera antes"
}

@test "ssoo-us --glusterfs --limpiar y la base no termina: conserva la imagen base anterior" {
    run bash "$SCRIPT" --glusterfs gluster-base </dev/null
    assert_success
    local antes
    antes="$(cksum < "$SILO/gluster-base.qcow2")"
    CI_PROVISION_WAIT_TIMEOUT=3 MOCK_CI_RUNNING=100000 \
        run bash "$SCRIPT" --si --limpiar --glusterfs gluster-base </dev/null
    assert_failure 70
    assert_output --partial "(nada que existiera antes de ejecutar el script se ha tocado)"
    [ "$(cksum < "$SILO/gluster-base.qcow2")" = "$antes" ]
    [ ! -e "$SILO/gluster-base.nueva.qcow2" ]
    # Si termina, la nueva ocupa el sitio de la anterior
    run bash "$SCRIPT" --si --limpiar --glusterfs gluster-base </dev/null
    assert_success
    assert_output --partial "disco $SILO/gluster-base.qcow2 eliminado"
    [ -e "$SILO/gluster-base.qcow2" ]
    [ ! -e "$SILO/gluster-base.nueva.qcow2" ]
}
