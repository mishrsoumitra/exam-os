#!/bin/bash
# Runs as root inside the test virtual machine, see hardware_test.py.
for _ in {1..300}; do
  [[ -e /run/exam/hardware.txt ]] && break
  sleep 1
done
sleep 3
python3 -c 'import socket; print("PYTHON", socket.AF_BLUETOOTH, socket.BTPROTO_HCI)'
echo "STATE $(systemctl show -P ActiveState exam-hardware.service)"
journalctl -b --no-pager -o cat -u exam-hardware.service

# The exam account must not be able to use Bluetooth, before or after the check.
cat > /tmp/try-bluetooth.py << 'EOF'
import errno, fcntl, socket
with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_RAW, socket.BTPROTO_HCI) as control:
    fcntl.ioctl(control, 0x400448C9, 0)
EOF
if setpriv --reuid=1000 --regid=1000 --clear-groups python3 /tmp/try-bluetooth.py 2>/dev/null; then
  echo "EXAM USER SWITCHED BLUETOOTH ON"
fi
python3 - << 'EOF'
import fcntl, socket, struct
info = bytearray(256)
with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_RAW, socket.BTPROTO_HCI) as control:
    fcntl.ioctl(control, 0x800448D3, info)
print("BLUETOOTH", "on" if struct.unpack_from("I", info, 16)[0] & 1 else "off")
EOF
command -v bluetoothd bluetoothctl && echo "PAIRING SOFTWARE FOUND"
echo DONE
