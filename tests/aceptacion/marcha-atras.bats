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
    assert_output --partial "Deshaciendo lo que se había creado en esta ejecución (espera a que termine):"
    refute_output --partial "Traceback"
    [ "$(llamadas "SIGINT")" -eq 1 ]
    ! dominio_existe "${USUARIO}-server1"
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
    ! dominio_existe "${USUARIO}-server1"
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

@test "ssoo-us si libvirt deja de contestar mientras deshace: borra lo demás y dice qué falta" {
    export MOCK_VIRT_INSTALL_CTRL_C=1 MOCK_CUELGA="destroy" CI_PROVISION_VIRSH_TIMEOUT=2
    SECONDS=0
    run bash "$SCRIPT" --extra-disks server1
    assert_failure 130
    (( SECONDS < 15 ))
    assert_output --partial "virsh destroy ${USUARIO}-server1; virsh undefine ${USUARIO}-server1 --snapshots-metadata"
    assert_output --partial "libvirt no contesta"
    refute_output --partial "Traceback"
    [ ! -e "$SILO/server1.qcow2" ]
    [ ! -e "$SILO/server1-vdb.qcow2" ]
    [ ! -e "$SILO/cloudinit-${USUARIO}-server1" ]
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
