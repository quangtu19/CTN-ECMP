#!/usr/bin/env bash
# Emergency fallback only: sets canonical equal4/L4/seed 12345, NOT prior snapshot.
set -Eeuo pipefail
if (( EUID != 0 )); then echo 'Chạy sudo bash RESTORE_V6.sh'; exit 1; fi
exec 9>/tmp/ctn_gd6_v6.lock
flock -n 9 || { echo 'Runner vẫn hoạt động; dừng runner trước.'; exit 1; }
r=clab-ctn-ecmp6v6-r1
docker exec "$r" ip -4 route replace 10.0.99.2/32 \
 nexthop via 10.0.12.2 dev eth2 weight 1 \
 nexthop via 10.0.13.2 dev eth3 weight 1 \
 nexthop via 10.0.14.2 dev eth4 weight 1 \
 nexthop via 10.0.15.2 dev eth5 weight 1
docker exec "$r" sysctl -w net.ipv4.fib_multipath_hash_policy=1
docker exec "$r" sysctl -w net.ipv4.fib_multipath_hash_seed=12345
docker exec "$r" ip -4 route show 10.0.99.2/32
