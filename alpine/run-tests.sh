#!/bin/bash
# alpine/run-tests.sh BUILD NAME TEST: packs the test ISOs and runs the main tests on them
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
case $3 in
  boot) try boot-time "$tests/boot_time.py" out/test/exam-os.iso results/boot-time ;;
  secure-boot) try secure-boot "$tests/lockdown_test.py" out/test/exam-os.iso results/secure-boot ;;
  bios) try bios "$tests/lockdown_test.py" out/test/exam-os.iso results/bios --bios ;;
  refused)
    try refused "$tests/lockdown_test.py" out/shipped/exam-os.iso results/refused --refused
    try no-student "$tests/lockdown_test.py" out/test/exam-os.iso results/no-student --no-student ;;
  *) try "$3" "$tests/hardware_test.py" out/hardware/exam-os.iso "results/$3" "${3#hardware-}" ;;
esac
cat "$GITHUB_STEP_SUMMARY" 2>/dev/null
for file in results/*.txt; do echo "::group::$file"; cut -c1-300 "$file" | (head -60; echo ...; tail -300); echo "::endgroup::"; done
echo "::group::journal"; cat results/*/journal.txt results/*/server.log results/*/start-1/journal.txt results/*/start-1/server.log results/*/serial.log 2>/dev/null | cut -c1-300 | tail -500; echo "::endgroup::"
for picture in results/*/last.png; do [[ -e $picture ]] && { echo "PICTURE $picture"; base64 -w 4000 "$picture"; echo "PICTURE-END"; }; done
echo "TESTS $name $3 failed:${failed:- none}"
[[ -z $failed ]]
