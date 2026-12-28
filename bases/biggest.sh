#!/bin/bash
# biggest.sh NAME ROOT: what is left, unpacked
name=$1; cd "${2:?}"
du -xsm usr/lib/firmware/* 2>/dev/null | sort -rn | head -22 | sed "s/^/BIG $name /"
du -xsm usr/share/* usr/libexec usr/bin usr/lib/python3* usr/lib64/python3* usr/lib/perl5 2>/dev/null | sort -rn | head -22 | sed "s/^/BIG $name /"
find usr/lib usr/lib64/ -type f -size +2M ! -path '*/firmware/*' ! -path '*/modules/*' -printf '%k %p\n' 2>/dev/null | sort -rnu | head -60 | awk -v n="$name" '{printf "BIG %s %d %s\n", n, $1/1024, $2}'
