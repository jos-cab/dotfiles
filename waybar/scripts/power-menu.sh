#!/bin/bash

# Power menu using wofi. Run it again to close it, also from a confirmation.
if [ "$1" != --session ]; then
  exec "$(dirname "$(readlink -f "$0")")/popup-toggle" power-menu.sh --session
fi

confirm() {
  [ "$(printf 'Yes\nNo\n' | wofi --dmenu --prompt "Confirm $1?")" = "Yes" ]
}

SELECTION=$(printf 'Shutdown\nReboot\nSleep\nLogout\n' | wofi --dmenu --prompt "Power Menu")

case $SELECTION in
  "Shutdown") confirm Shutdown && systemctl poweroff ;;
  "Reboot") confirm Reboot && systemctl reboot ;;
  "Sleep") confirm Sleep && systemctl suspend ;;
  "Logout") confirm Logout && loginctl terminate-user "$(whoami)" ;;
esac
