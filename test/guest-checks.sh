#!/bin/bash
# Runs as root inside the test virtual machine. The shipped image does not
# contain it: boot-test.py injects it through a QEMU-only setting.
as_exam=(setpriv --reuid=1000 --regid=1000 --clear-groups)
run() { printf '\n## %s\n' "$1"; shift; timeout 30 "$@" 2>&1; echo "[exit $?]"; }
run "kernel" uname -r
run "command line" cat /proc/cmdline
run "secure boot (last byte 1 = on)" od -An -tu1 /sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c
run "kernel lockdown" cat /sys/kernel/security/lockdown
run "boot time" systemd-analyze time
run "critical chain" systemd-analyze critical-chain --no-pager exam-kiosk.service
run "slowest units" bash -c 'systemd-analyze blame --no-pager | head -25'
run "failed units" systemctl --failed --no-pager --plain
run "kiosk" systemctl status exam-kiosk.service --no-pager -l -n 40
run "active console" cat /sys/class/tty/tty0/active
run "login prompts" bash -c 'systemctl list-units --all --plain --no-pager "*getty*"; pgrep -a "getty|login"'
run "disks" lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINTS
run "disk mounts" bash -c 'grep -E "^/dev/" /proc/mounts'
run "exam user mounts the internal disk" "${as_exam[@]}" mount /dev/vda /mnt
run "exam user reads the internal disk" "${as_exam[@]}" head -c 16 /dev/vda
run "exam user becomes root" "${as_exam[@]}" su -c id root
run "exam user groups" id exam
run "setuid programs" find / -xdev -perm -4000 -type f
run "root reaches open port 9000 (control, must work)" bash -c 'exec 3<>/dev/tcp/10.0.2.2/9000'
run "exam user reaches open port 9000 (must fail)" "${as_exam[@]}" bash -c 'exec 3<>/dev/tcp/10.0.2.2/9000'
# Point the unfiltered system resolver at the test DNS, which knows every name.
resolvectl dns "$(ip -o route show default | sed 's/.* dev \([^ ]*\).*/\1/;q')" 10.0.2.2:10000
resolvectl domain "$(ip -o route show default | sed 's/.* dev \([^ ]*\).*/\1/;q')" '~.'
run "root reaches an unlisted host (control, must work)" bash -c 'exec 3<>/dev/tcp/@OWN_ADDRESS@/8000'
run "exam user reaches an unlisted host by address (must fail)" "${as_exam[@]}" bash -c 'exec 3<>/dev/tcp/@OWN_ADDRESS@/8000'
run "system resolver knows blocked.test (control, must work)" resolvectl query blocked.test
run "exam user looks up blocked.test (must fail)" "${as_exam[@]}" getent ahostsv4 blocked.test
run "exam user asks the unfiltered resolver (must fail)" "${as_exam[@]}" bash -c 'exec 3<>/dev/tcp/127.0.0.53/53'
run "exam user reaches allowed.test (must work)" "${as_exam[@]}" bash -c 'exec 3<>/dev/tcp/allowed.test/8000'
run "addresses now allowed" nft list set inet exam allowed4
run "exam user changes the firewall (must fail)" "${as_exam[@]}" nft flush ruleset
run "exam-dns" systemctl status exam-dns.service --no-pager -n 15
run "sysrq" cat /proc/sys/kernel/sysrq
run "listening ports" ss -tulpn
run "memory" free -m
run "web sandbox" bash -c 'ps -eo user:12,args | grep -E "bwrap|WebKit|cage|kiosk" | grep -v grep | cut -c1-160'
run "kernel errors" bash -c 'dmesg --level=emerg,alert,crit,err | tail -20'
run "apparmor denials" bash -c 'dmesg | grep -i "apparmor=\"DENIED\"" | tail'
