# Lo comparten los simuladores de ssoo-us (virsh y virt-install): mandar una
# señal a provision en un momento dado, como un Ctrl+C del alumno o una sesión
# SSH que se corta.
#
#   MOCK_SENAL="ORDEN:SEÑAL"  la primera vez que se llama a ORDEN («virt-install»
#                           o una orden de virsh), antes de hacer nada, manda
#                           SEÑAL (INT, HUP...) al proceso que la ha llamado
#   MOCK_SENAL_CIERRA=FICHERO  antes de la señal, mata el proceso cuyo PID está en
#                           FICHERO (el que lee la salida: la terminal se cierra)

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
