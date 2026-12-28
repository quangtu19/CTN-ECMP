#!/usr/bin/env bash
# Independent safety checks — non-mutating.
set -Eeuo pipefail
if (( EUID != 0 )); then echo 'Hay dung sudo bash ./ctn_gd5_check_4ecmp.sh' >&2; exit 2; fi
p='clab-ctn-ecmp4-'
c(){ docker exec "${p}$1" "${@:2}"; }
for n in s r1 r2 r3 r4 r5 d; do
  docker inspect -f '{{.State.Running}}' "${p}$n" | grep -qx true || { echo "Container $n chua chay" >&2; exit 1; }
done
echo '=== Source route ==='
c s ip -4 route get 10.0.99.2 | tee /tmp/ctn_gd5_source_route.txt
if grep -Eq '\bdev eth0\b' /tmp/ctn_gd5_source_route.txt; then echo 'LOI: Source dang di bang eth0 management' >&2; exit 1; fi
echo '=== Router ECMP full route ==='
c r1 ip -4 route show 10.0.99.2/32 | tee /tmp/ctn_gd5_ecmp_route.txt
for iface in eth2 eth3 eth4 eth5; do
  if ! grep -q "dev $iface weight 1" /tmp/ctn_gd5_ecmp_route.txt; then
    echo "LOI: thieu nexthop $iface trong multipath route" >&2; exit 1;
  fi
done
count=$(grep -o 'nexthop via' /tmp/ctn_gd5_ecmp_route.txt | wc -l)
if [[ "$count" -ne 4 ]]; then echo "LOI: can 4 next-hop, co $count" >&2; exit 1; fi
for n in r1 r2 r3 r4 r5; do
  f=$(c "$n" sysctl -n net.ipv4.ip_forward | tr -d '\r')
  [[ "$f" == '1' ]] || { echo "LOI: $n ip_forward=$f" >&2; exit 1; }
done
echo '=== D loopback ==='
c d ip -4 -br addr show lo
c d ip -4 addr show lo | grep -q '10.0.99.2/32' || { echo 'LOI: D thieu lo 10.0.99.2/32' >&2; exit 1; }
echo '=== Ground truth ECMP hash ==='
c r1 sysctl net.ipv4.fib_multipath_hash_policy
c r1 sysctl net.ipv4.fib_multipath_hash_fields || true
echo '=== Connectivity (co the co ICMP replies) ==='
c s ping -n -c 3 -W 2 10.0.99.2 || { echo 'PING KHONG DAT: dung, kiem tra data-plane'; exit 1; }
echo 'VALIDATION PASS. Chua ket luan 4 egress da duoc su dung; chay probe L4 de kiem tra.'
