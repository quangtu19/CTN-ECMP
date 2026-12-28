#!/usr/bin/env bash
# Internal setup body, called by setup_lab.sh under lab_lock.py.
set -Eeuo pipefail
cd "$(dirname "$0")"
if (( EUID != 0 )); then echo 'Use sudo bash setup_lab.sh' >&2; exit 2; fi
# Require the inherited, already-locked FD; reject direct accidental invocation.
python3 -B - <<'CHECK_LOCK'
import os,sys,fcntl,stat
from pathlib import Path
path=Path('/tmp/ctn_g7_v3.lock');target=path.stat();found=False
for entry in Path('/proc/self/fd').iterdir():
 try:
  fd=int(entry.name);s=os.fstat(fd)
  if (s.st_dev,s.st_ino)==(target.st_dev,target.st_ino):found=True
 except (OSError,ValueError):pass
if not found:raise SystemExit('Use setup_lab.sh; inherited lab lock missing')
CHECK_LOCK
TOPO='ctn-g7.clab.yml'
if docker inspect clab-ctn-g7-v3-r1 >/dev/null 2>&1; then
  for n in s r1 r2 r3 r4 r5 d; do
    test "$(docker inspect -f '{{.State.Running}}' "clab-ctn-g7-v3-$n")" = true || { echo 'Lab G7 chưa đủ node đang chạy; khởi động lại container trước.' >&2; exit 1; }
  done
else
  containerlab deploy -t "$TOPO"
fi
NODEPREFIX='clab-ctn-g7-v3-'
node(){ docker exec "${NODEPREFIX}${1}" "${@:2}"; }
addr(){ node "$1" ip -4 addr replace "$3" dev "$2"; node "$1" ip link set "$2" up; }
route(){ local which="$1"; shift; node "$which" ip -4 route replace "$@"; }
addr s eth1 10.0.1.2/30
addr r1 eth1 10.0.1.1/30
addr r1 eth2 10.0.12.1/30
addr r1 eth3 10.0.13.1/30
addr r1 eth4 10.0.14.1/30
addr r1 eth5 10.0.15.1/30
for n in 2 3 4 5; do
  addr "r$n" eth1 "10.0.1${n}.2/30"
  addr "r$n" eth2 "10.0.${n}4.1/30"
  addr d "eth$((n-1))" "10.0.${n}4.2/30"
  node "r$n" sysctl -w net.ipv4.ip_forward=1 >/dev/null
  route "r$n" 10.0.99.2/32 via "10.0.${n}4.2" dev eth2
  route "r$n" 10.0.1.2/32 via "10.0.1${n}.1" dev eth1
done
node d ip link set lo up
node d ip -4 addr replace 10.0.99.2/32 dev lo
route d 10.0.1.2/32 via 10.0.24.1 dev eth1
node r1 sysctl -w net.ipv4.ip_forward=1 >/dev/null
route s 10.0.99.2/32 via 10.0.1.1 dev eth1
route r1 10.0.99.2/32 \
  nexthop via 10.0.12.2 dev eth2 weight 1 \
  nexthop via 10.0.13.2 dev eth3 weight 1 \
  nexthop via 10.0.14.2 dev eth4 weight 1 \
  nexthop via 10.0.15.2 dev eth5 weight 1
# IMPORTANT: kernel documentation: toggling ip_forward resets IPv4 conf knobs.
# Therefore disable rp_filter AFTER enabling forwarding on routers.
for n in s r1 r2 r3 r4 r5 d; do
  # Anti-spoof reverse-path filtering may disrupt asymmetric reply paths.
  node "$n" sysctl -w net.ipv4.conf.all.rp_filter=0 >/dev/null
  node "$n" sysctl -w net.ipv4.conf.default.rp_filter=0 >/dev/null
  for p in eth0 eth1 eth2 eth3 eth4 eth5; do
    if node "$n" ip link show dev "$p" >/dev/null 2>&1; then
      node "$n" sysctl -w "net.ipv4.conf.${p}.rp_filter=0" >/dev/null
    fi
  done
done
# Set ground truth to L3 by default. Always change explicitly before each experiment.
node r1 sysctl -w net.ipv4.fib_multipath_hash_policy=0 >/dev/null
echo 'OK: da cau hinh 4 next-hop ECMP, 7 node, 9 data-plane links.'
python3 g7.py check
