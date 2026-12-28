#!/usr/bin/env bash
# Supported profiles, scoped to R1 netns only.
set -Eeuo pipefail
[[ $EUID == 0 ]] || { echo 'sudo bash ./ctn_gd5_policy.sh {l3|l4|sport|dport|both|show}' >&2; exit 2; }
mode="${1:-show}"
r='clab-ctn-ecmp4-r1'
get(){ docker exec "$r" sysctl -n "net.ipv4.$1"; }
setp(){ docker exec "$r" sysctl -w "net.ipv4.$1=$2"; }
case "$mode" in
 show) ;;
 l3) setp fib_multipath_hash_policy 0 ;;
 l4) setp fib_multipath_hash_policy 1 ;;
 sport|dport|both)
   # L3 fields 0x0007; source port 0x0010; destination port 0x0020.
   case "$mode" in sport) fields=23;;dport) fields=39;;both) fields=55;;esac
   setp fib_multipath_hash_fields "$fields"
   setp fib_multipath_hash_policy 3
   ;;
 *) echo 'Gia tri hop le: l3 | l4 | sport | dport | both | show' >&2; exit 2;;
esac
echo "Current policy: $(get fib_multipath_hash_policy)"
echo "Current fields: $(get fib_multipath_hash_fields 2>/dev/null || echo 'UNSUPPORTED')"
