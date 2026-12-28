#!/bin/bash
# alpine/run-tests.sh BUILD NAME: packs the test ISOs and runs the main tests on them
set -uo pipefail
build=$1 name=$2 repo=$(cd "$(dirname "$0")/.." && pwd)
export BUILD_DIR=$build SNAPSHOT=20261226T000000Z
tests=$build/test; mkdir -p "$tests" results out
cp "$repo"/test/* "$tests/"; cp "$repo"/alpine/test/* "$tests/"
pack() { sudo --preserve-env=BUILD_DIR,SNAPSHOT OUT_DIR="$PWD/out/$1" EXAM_CONF="$repo/$2" "$repo/build.sh" iso > "results/pack-$1.txt" 2>&1 || cat "results/pack-$1.txt"; }
pack test test/exam.conf; pack hardware test/hardware.conf; pack shipped exam.example.conf
sudo chown -R "$USER" out
stat -c 'SIZE %s bytes %n' out/*/exam-os.iso
failed=
try() { # NAME COMMAND...
  local what=$1; shift
  if timeout 420 python3 "$@" > "results/$what.txt" 2>&1; then echo "OK   $what"; else echo "FAIL $what"; failed+=" $what"; fi
}
cd "$repo" || exit
# One at a time: they share ports, and a busy processor would spoil the times.
try boot-time "$tests/boot_time.py" out/test/exam-os.iso results/boot-time
try secure-boot "$tests/lockdown_test.py" out/test/exam-os.iso results/secure-boot
if [[ ! -s results/secure-boot/journal.txt ]]; then
  echo "never reported back"; failed+=" start"
else
  try bios "$tests/lockdown_test.py" out/test/exam-os.iso results/bios --bios
  try refused "$tests/lockdown_test.py" out/shipped/exam-os.iso results/refused --refused
  try no-student "$tests/lockdown_test.py" out/test/exam-os.iso results/no-student --no-student
  for kind in healthy problems app; do try "hardware-$kind" "$tests/hardware_test.py" out/hardware/exam-os.iso "results/hardware-$kind" "$kind"; done
fi
for file in results/*.txt; do echo "::group::$file"; cut -c1-300 "$file" | tail -400; echo "::endgroup::"; done
echo "::group::journal"; cat results/secure-boot/journal.txt results/secure-boot/server.log 2>/dev/null | cut -c1-300 | tail -500; echo "::endgroup::"
for picture in results/secure-boot/last.png; do [[ -e $picture ]] && { echo "PICTURE $picture"; base64 -w 4000 "$picture"; echo "PICTURE-END"; }; done
echo "TESTS $name failed:${failed:- none}"
[[ -z $failed ]]
