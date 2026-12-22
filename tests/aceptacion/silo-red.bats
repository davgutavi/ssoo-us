#!/usr/bin/env bats
# Tests de aceptación de ssoo-us (no se importan de ci-provision): si el alumno
# no tiene silo o red virtual, provision ofrece crearlos; y, al eliminar, si
# libvirt o qemu-img no contestan sobre los discos del silo, no se elimina
# nada. Con el entorno de
# ci-provision.bats y un virsh que, además, sabe de silos y crea redes
# (mocks-ssoo-us/virsh). Sin terminal, no se puede preguntar: con --si.

setup() {
    load 'helpers'
    load 'bats/bats-support/load'
    load 'bats/bats-assert/load'
    preparar_entorno
    export PATH="$ACEPTACION_DIR/mocks-ssoo-us:$PATH"
}

@test "ssoo-us sin silo ni red, con --si: crea el silo, la red y la máquina" {
    rm -rf "$SILO"
    quitar_red "${USUARIO}-red"
    definir_red "otro-red" 192.168.1.1 255.255.255.0 192.168.1.128 192.168.1.254
    echo "192.168.2.0/24 dev eth1 proto kernel scope link src 192.168.2.5" > "$MOCK_STATE/rutas"
    # Con la umask de una cuenta con grupo propio (002), como en los servidores
    umask 002
    run bash "$SCRIPT" --si --no-wait server1 </dev/null
    assert_success
    assert_output --partial "No tiene silo: el directorio $SILO"
    assert_output --partial "✔ Silo creado: $SILO"
    assert_output --partial "✔ Registrado en libvirt como '${USUARIO}-imagenesMV'"
    assert_output --partial "No tiene red virtual. Se creará '${USUARIO}-red': NAT, 192.168.3.0/24"
    assert_output --partial "✔ Red virtual creada: ${USUARIO}-red (192.168.3.0/24"
    [ "$(llamadas "^virsh pool-define-as ${USUARIO}-imagenesMV dir --target $SILO\$")" -eq 1 ]
    [ "$(cat "$MOCK_STATE/silo-${USUARIO}-imagenesMV")" = "$SILO" ]
    [ -f "$MOCK_STATE/silo-${USUARIO}-imagenesMV.activo" ]
    grep -qF "<ip address='192.168.3.1' netmask='255.255.255.0'>" "$MOCK_STATE/red-${USUARIO}-red.xml"
    [ ! -f "$MOCK_STATE/red-${USUARIO}-red.inactiva" ]
    [ -f "$MOCK_STATE/red-${USUARIO}-red.autostart" ]
    # Y la máquina, en la red nueva y en el silo nuevo
    dominio_existe "${USUARIO}-server1"
    [ -e "$SILO/server1.qcow2" ]
    # La imagen descargada, en 0644 aunque la umask sea 002 (no la puede
    # escribir el grupo kvm cuando libvirt se la asigna)
    local imagen="$SILO/noble-server-cloudimg-amd64.img"
    [ "$(stat -f %Lp "$imagen" 2>/dev/null || stat -c %a "$imagen")" = "644" ]
    grep -q "network=${USUARIO}-red" "$MOCK_STATE/log"
}

@test "ssoo-us sin silo y sin terminal: error 30, sin crear nada" {
    rm -rf "$SILO"
    run bash "$SCRIPT" server1 </dev/null
    assert_failure 30
    [ ! -e "$SILO" ]
    [ "$(llamadas '^virsh pool-')" -eq 0 ]
}

@test "ssoo-us sin red y sin terminal: error 40, sin crear nada" {
    quitar_red "${USUARIO}-red"
    run bash "$SCRIPT" server1 </dev/null
    assert_failure 40
    [ "$(llamadas '^virsh net-define')" -eq 0 ]
}

@test "ssoo-us sin red, con --si y --dry-run: no la crea (error 40)" {
    quitar_red "${USUARIO}-red"
    run bash "$SCRIPT" --si --dry-run server1 </dev/null
    assert_failure 40
    [ "$(llamadas '^virsh net-define')" -eq 0 ]
}

@test "ssoo-us --listar sin silo: error 30, también con --si" {
    rm -rf "$SILO"
    run bash "$SCRIPT" --si --listar </dev/null
    assert_failure 30
    [ ! -e "$SILO" ]
}

@test "ssoo-us sin red, si ninguna arranca: prueba cinco, se deshace y error 40" {
    quitar_red "${USUARIO}-red"
    MOCK_FALLA="net-start" run bash "$SCRIPT" --si --no-wait server1 </dev/null
    assert_failure 40
    assert_output --partial "Se ha deshecho. Se ha probado con: 192.168.1.0/24, 192.168.2.0/24,"
    [ "$(llamadas "^virsh net-start ${USUARIO}-red\$")" -eq 5 ]
    [ "$(llamadas "^virsh net-undefine ${USUARIO}-red\$")" -eq 5 ]
    [ ! -f "$MOCK_STATE/red-${USUARIO}-red.xml" ]
}

@test "ssoo-us sin silo, si libvirt no deja registrarlo: avisa y sigue con el directorio" {
    rm -rf "$SILO"
    MOCK_FALLA="pool-define-as" run bash "$SCRIPT" --si --no-wait server1 </dev/null
    assert_success
    assert_output --partial "AVISO: no se ha podido registrar el silo en libvirt"
    [ -e "$SILO/server1.qcow2" ]
}

@test "ssoo-us sin red y con una IP fija de otra: crea la red, error 41 con las IP libres; con una de ellas, la máquina" {
    quitar_red "${USUARIO}-red"
    run bash "$SCRIPT" --si --no-wait --extra-disks server1 192.168.202.2 </dev/null
    assert_failure 41
    assert_output --partial "✔ Red virtual creada: ${USUARIO}-red (192.168.1.0/24"
    assert_output --partial "La IP '192.168.202.2' no pertenece a la red '${USUARIO}-red'"
    assert_output --partial "192.168.1.2 - 192.168.1.127"
    [ ! -e "$SILO/server1.qcow2" ]
    # La red se queda: basta con repetir la orden con una IP de las que dice
    run bash "$SCRIPT" --si --no-wait --extra-disks server1 192.168.1.2 </dev/null
    assert_success
    dominio_existe "${USUARIO}-server1"
}

@test "ssoo-us --eliminar-todo si libvirt no dice qué discos usa una máquina: error 38, sin eliminar nada" {
    run bash "$SCRIPT" --si --no-wait server1 </dev/null
    assert_success
    MOCK_FALLA=domblklist run bash "$SCRIPT" --si --eliminar-todo </dev/null
    assert_failure 38
    assert_output --partial "virsh domblklist"
    dominio_existe "${USUARIO}-server1"
    [ -e "$SILO/server1.qcow2" ]
}

@test "ssoo-us --eliminar con un disco del silo que no se puede leer: error 22, sin eliminar nada" {
    run bash "$SCRIPT" --si --no-wait server1 </dev/null
    assert_success
    qemu-img create -f qcow2 "$SILO/roto.qcow2" 1G >/dev/null
    chmod 000 "$SILO/roto.qcow2"
    run bash "$SCRIPT" --si --eliminar server1 </dev/null
    chmod 644 "$SILO/roto.qcow2"
    assert_failure 22
    assert_output --partial "ls -l $SILO/roto.qcow2"
    dominio_existe "${USUARIO}-server1"
    [ -e "$SILO/server1.qcow2" ]
}

@test "ssoo-us --limpiar con menos discos que la máquina anterior: dice cuáles quedan sueltos" {
    run bash "$SCRIPT" --si --no-wait --extra-disks server1 </dev/null
    assert_success
    # Con los mismos discos no queda ninguno
    run bash "$SCRIPT" --si --no-wait --limpiar --extra-disks server1 </dev/null
    assert_success
    refute_output --partial "quedarán sueltos"
    run bash "$SCRIPT" --si --no-wait --limpiar server1 </dev/null
    assert_success
    assert_output --partial "no se eliminan y quedarán sueltos en su silo:"
    assert_output --partial "  rm $SILO/server1-vdb.qcow2 $SILO/server1-vdc.qcow2 "
    [ -e "$SILO/server1-vdg.qcow2" ]
    dominio_existe "${USUARIO}-server1"
}

@test "ssoo-us --limpiar y --eliminar eliminan una máquina con estado guardado" {
    run bash "$SCRIPT" --si --no-wait server1 </dev/null
    assert_success
    export MOCK_ESTADO_GUARDADO="${USUARIO}-server1"
    run bash "$SCRIPT" --si --no-wait --limpiar server1 </dev/null
    assert_success
    assert_output --partial "✔ dominio ${USUARIO}-server1 eliminado"
    run bash "$SCRIPT" --si --eliminar server1 </dev/null
    assert_success
    ! dominio_existe "${USUARIO}-server1" || false
    [ ! -e "$SILO/server1.qcow2" ]
}

@test "ssoo-us --eliminar si no puede eliminar una máquina: elimina las demás, conserva lo de esa y da la orden" {
    run bash "$SCRIPT" --si --no-wait server1 </dev/null
    assert_success
    run bash "$SCRIPT" --si --no-wait --extra-disks server2 </dev/null
    assert_success
    MOCK_FALLA=undefine MOCK_FALLA_DE="${USUARIO}-server1" \
        run bash "$SCRIPT" --si --eliminar server1 server2 </dev/null
    assert_failure 22
    refute_output --partial "Traceback"
    assert_output --partial "✔ máquina ${USUARIO}-server2 eliminada"
    assert_output --partial "No se ha podido eliminar la máquina:"$'\n'"  ${USUARIO}-server1: undefine ha fallado (simulado)"
    assert_output --partial "Ha quedado apagada, y se conserva lo suyo:"
    assert_output --partial "provision --eliminar server1"$'\n'
    assert_output --partial "virsh undefine ${USUARIO}-server1 --snapshots-metadata --managed-save --checkpoints-metadata --nvram"
    dominio_existe "${USUARIO}-server1"
    [ -e "$SILO/server1.qcow2" ]
    [ -e "$SILO/cloudinit-${USUARIO}-server1" ]
    [ -e "$SILO/server1-ficha.txt" ]
    ! dominio_existe "${USUARIO}-server2" || false
    [ ! -e "$SILO/server2.qcow2" ]
    [ ! -e "$SILO/server2-vdb.qcow2" ]
    [ ! -e "$SILO/cloudinit-${USUARIO}-server2" ]
    [ ! -e "$SILO/server2-ficha.txt" ]
}

@test "ssoo-us con la imagen cloud del silo ya usada como disco: error 36, sin crear nada ni tocarla" {
    imagen="$SILO/noble-server-cloudimg-amd64.img"
    qemu-img snapshot -c inicio "$imagen"
    run bash "$SCRIPT" --si --no-wait server1 </dev/null
    assert_failure 36
    assert_output --partial "tiene instantáneas (inicio)"
    assert_output --partial "mv $imagen $SILO/noble-server-cloudimg-amd64-usada.img"
    ! dominio_existe "${USUARIO}-server1" || false
    [ ! -e "$SILO/server1.qcow2" ]
    [ ! -e "$SILO/cloudinit-${USUARIO}-server1" ]
    qemu-img snapshot -l "$imagen" | grep -q inicio
}
