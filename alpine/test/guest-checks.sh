#!/bin/bash
# Runs as root inside the test virtual machine. The shipped image does not
# contain it. Prints one "PASS name" or "FAIL name" line per check.
# shellcheck disable=SC2016,SC2001
as_exam=(setpriv --reuid=1000 --regid=1000 --clear-groups)

works() { check 0 "$@"; }
fails() { check 1 "blocked: $1" "${@:2}"; }
check() {
  local want=$1 name=$2 output got=0
  shift 2
  # Without /dev/null, a check such as su would read the rest of this script.
  output=$(timeout 20 "$@" 2>&1 < /dev/null) || got=1
  if [[ $got == "$want" ]]; then echo "PASS $name"; else echo "FAIL $name"; fi
  [[ -z $output ]] || sed 's/^/     /' <<< "$output" | head -20
}
connect() { printf 'exec 3<>/dev/tcp/%s/%s' "$1" "$2"; }

if [[ -d /sys/firmware/efi ]]; then
  works "Secure Boot is on" bash -c \
    '[[ $(od -An -tu1 -j4 /sys/firmware/efi/efivars/SecureBoot-*) -eq 1 ]]'
  works "kernel lockdown is active" grep -E '\[(integrity|confidentiality)\]' /sys/kernel/security/lockdown
fi
works "no service failed" bash -c '! grep "Scheduled restart" /run/log/exam.log'
works "the exam did not restart" bash -c '! grep "exam-kiosk.service: Scheduled restart" /run/log/exam.log'
works "screen stays on the exam console" grep -x tty1 /sys/class/tty/tty0/active
fails "a login prompt" pgrep -a getty
works "magic SysRq is off" grep -x 0 /proc/sys/kernel/sysrq
fails "mounting of the internal disk at start" grep -E '^/dev/vda' /proc/mounts
fails "exam user mounts the internal disk" "${as_exam[@]}" mount /dev/vda /mnt
fails "exam user reads the internal disk" "${as_exam[@]}" head -c 16 /dev/vda
fails "exam user becomes root" "${as_exam[@]}" su -c id root
fails "sudo" bash -c "command -v sudo"
fails "first-start questions" pgrep -a firstboot
works "browser sandbox is running" pgrep -u exam bwrap
fails "services listening on the network" bash -c "ss -Htln | grep -vE '127\.0\.0\.|\[::1\]'"

# Network rules. Each "root" line is a control: it proves the target is up.
works "root reaches port 9000" bash -c "$(connect 10.0.2.2 9000)"
fails "exam user reaches port 9000" "${as_exam[@]}" bash -c "$(connect 10.0.2.2 9000)"
works "root reaches an unlisted host" bash -c "$(connect @OWN_ADDRESS@ 8000)"
fails "exam user reaches an unlisted host" "${as_exam[@]}" bash -c "$(connect @OWN_ADDRESS@ 8000)"
# Point exam-dns at the test DNS, which knows every name. There is no other resolver.
sed -i 's,/#$,/10.0.2.2#10000,' /run/exam/dnsmasq.conf
pkill dnsmasq
sleep 2.5
ask='import socket, sys; s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(3)
s.sendto(b"\0\1\1\0\0\1\0\0\0\0\0\0\7blocked\4test\0\0\1\0\1", ("10.0.2.2", 10000)); print(s.recv(500)[-4:])'
works "test DNS knows blocked.test" python3 -c "$ask"
fails "exam user looks up blocked.test" "${as_exam[@]}" getent ahostsv4 blocked.test
fails "exam user asks the unfiltered resolver" "${as_exam[@]}" python3 -c "$ask"
works "exam user reaches allowed.test" "${as_exam[@]}" bash -c "$(connect allowed.test 8000)"
fails "exam user changes the firewall" "${as_exam[@]}" nft flush ruleset
echo "DONE"
