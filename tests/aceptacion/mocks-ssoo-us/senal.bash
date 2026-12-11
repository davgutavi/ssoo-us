# Lo comparten los simuladores de ssoo-us (virsh y virt-install): mandar una
# señal a provision en un momento dado, como un Ctrl+C del alumno o una sesión
# SSH que se corta.
#
#   MOCK_SENAL="ORDEN:SEÑAL"  la primera vez que se llama a ORDEN («virt-install»
#                           o una orden de virsh), antes de hacer nada, manda
#                           SEÑAL (INT, HUP...) al proceso que la ha llamado
#   MOCK_SENAL_CIERRA=FICHERO  antes de la señal, mata el proceso cuyo PID está en
#                           FICHERO (el que lee la salida: la terminal se cierra)
#   MOCK_ESPERA="ORDEN:FICHERO"  la primera vez que se llama a ORDEN, antes de hacer
#                           nada, crea FICHERO.llegado y espera (hasta 30 s) a que
#                           exista FICHERO: el test para ahí una ejecución y lanza
#                           otra a la vez
#   MOCK_ESPERA_DE=DOMINIO  con MOCK_ESPERA, solo una llamada que lleve ese dominio

# mandar_senal_si_toca ORDEN TEXTO_DEL_REGISTRO
mandar_senal_si_toca() {
    local estado="${MOCK_STATE:?MOCK_STATE no definido}" lector
    if [[ -z "${MOCK_SENAL:-}" || "$1" != "${MOCK_SENAL%%:*}" || -f "$estado/senal-enviada" ]]; then
        return 0
    fi
    touch "$estado/senal-enviada"
    echo "$2 (antes, SIG${MOCK_SENAL#*:})" >> "$estado/log"
    if [[ -n "${MOCK_SENAL_CIERRA:-}" ]]; then
        lector="$(cat "$MOCK_SENAL_CIERRA")"
        kill "$lector"
        while kill -0 "$lector" 2>/dev/null; do sleep 0.05; done
    fi
    kill -s "${MOCK_SENAL#*:}" "$PPID"
}

# esperar_si_toca ORDEN TEXTO_DEL_REGISTRO
esperar_si_toca() {
    local estado="${MOCK_STATE:?MOCK_STATE no definido}" fichero n
    if [[ -z "${MOCK_ESPERA:-}" || "$1" != "${MOCK_ESPERA%%:*}" || -f "$estado/espera-hecha" ]]; then
        return 0
    fi
    if [[ -n "${MOCK_ESPERA_DE:-}" && " $2 " != *" $MOCK_ESPERA_DE "* ]]; then
        return 0
    fi
    touch "$estado/espera-hecha"
    fichero="${MOCK_ESPERA#*:}"
    echo "$2 (espera)" >> "$estado/log"
    touch "$fichero.llegado"
    for (( n = 0; n < 300; n++ )); do
        [[ -e "$fichero" ]] && return 0
        sleep 0.1
    done
}
