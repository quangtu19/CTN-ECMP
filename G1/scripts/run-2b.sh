#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
mode="${1:-}"; field="${2:-}"
case "$mode" in l3) policy=0;;l4) policy=1;;*) echo 'Usage: sudo bash scripts/run-2b.sh {l3|l4} {sport|dport}'; exit 2;;esac
case "$field" in sport|dport);;*) echo 'field must be sport or dport';exit 2;;esac
(( EUID==0 )) || { echo 'Use sudo';exit 1; }
r1=clab-ctn-ecmp-r1;s=clab-ctn-ecmp-s
for n in "$r1" "$s";do [[ "$(docker inspect -f '{{.State.Running}}' "$n" 2>/dev/null)" == true ]] || { echo "ERROR: $n not running";exit 1; };done
mkdir -p captures/2b
prefix="captures/2b/${mode}-${field}"
docker exec "$r1" sysctl -w net.ipv4.fib_multipath_hash_policy="$policy"
if docker exec "$r1" test -f /proc/sys/net/ipv4/fib_multipath_hash_seed;then docker exec "$r1" sysctl -w net.ipv4.fib_multipath_hash_seed=12345;fi
docker exec "$r1" ip -4 route show 10.0.99.2/32 > "${prefix}-route.txt"
grep -q 'nexthop' "${prefix}-route.txt" || { echo 'ERROR: no ECMP route';cat "${prefix}-route.txt";exit 1; }
docker exec "$r1" sysctl -n net.ipv4.fib_multipath_hash_policy > "${prefix}-policy.txt"
uname -r > "${prefix}-kernel.txt"
r1pid="$(docker inspect -f '{{.State.Pid}}' "$r1")"
nsenter -t "$r1pid" -n tcpdump -i eth2 -n -s 0 -U -w "$PWD/${prefix}-r2.pcap" 'udp and src host 10.0.1.2 and dst host 10.0.99.2' > "${prefix}-r2.log" 2>&1 &
a=$!
nsenter -t "$r1pid" -n tcpdump -i eth3 -n -s 0 -U -w "$PWD/${prefix}-r3.pcap" 'udp and src host 10.0.1.2 and dst host 10.0.99.2' > "${prefix}-r3.log" 2>&1 &
b=$!
cleanup(){ kill -TERM "$a" "$b" 2>/dev/null || true;wait "$a" "$b" 2>/dev/null || true;}
trap cleanup EXIT
sleep 2
kill -0 "$a";kill -0 "$b"
docker cp probe-2b.py "$s:/tmp/ctn-probe-2b.py"
docker exec "$s" python /tmp/ctn-probe-2b.py --field "$field" --base 40000 --values 64 --repeat 3 --out /tmp/ctn2b-probes.csv
sleep 2
cleanup;trap - EXIT
docker cp "$s:/tmp/ctn2b-probes.csv" "${prefix}-probes.csv"
docker cp analyze-2b.py "$s:/tmp/ctn-analyze-2b.py"
docker cp "${prefix}-r2.pcap" "$s:/tmp/ctn2b-r2.pcap"
docker cp "${prefix}-r3.pcap" "$s:/tmp/ctn2b-r3.pcap"
docker exec "$s" python /tmp/ctn-analyze-2b.py --a /tmp/ctn2b-r2.pcap --b /tmp/ctn2b-r3.pcap --sent /tmp/ctn2b-probes.csv --field "$field" | tee "${prefix}-summary.txt"
echo "Saved: ${prefix}-*"
