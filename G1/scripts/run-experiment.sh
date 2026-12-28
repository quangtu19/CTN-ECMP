#!/usr/bin/env bash
# Run as: sudo bash scripts/run-experiment.sh l3   (or l4)
set -Eeuo pipefail
cd "$(dirname "$0")/.."
mode="${1:-}"
case "$mode" in l3) policy=0 ;; l4) policy=1 ;; *) echo "Usage: sudo bash scripts/run-experiment.sh {l3|l4}" >&2; exit 2 ;; esac
if (( EUID != 0 )); then echo "Run with sudo" >&2; exit 1; fi
r1=clab-ctn-ecmp-r1
s=clab-ctn-ecmp-s
mkdir -p captures
if ! docker inspect "$r1" >/dev/null 2>&1; then echo "Lab not deployed" >&2; exit 1; fi

echo "Setting Linux ECMP hash policy=$policy on $r1"
docker exec "$r1" sysctl -w net.ipv4.fib_multipath_hash_policy="$policy"
# Fix the hash seed where supported, for repeatability in the same kernel version.
if docker exec "$r1" test -f /proc/sys/net/ipv4/fib_multipath_hash_seed; then
    docker exec "$r1" sysctl -w net.ipv4.fib_multipath_hash_seed=12345
    docker exec "$r1" sysctl -n net.ipv4.fib_multipath_hash_seed > "captures/${mode}-seed.txt"
fi
docker exec "$r1" sysctl -n net.ipv4.fib_multipath_hash_policy > "captures/${mode}-policy.txt"
docker exec "$r1" ip -4 route show 10.0.99.2/32 > "captures/${mode}-route.txt"
if ! grep -q 'nexthop' "captures/${mode}-route.txt"; then
    echo 'ERROR: Multipath route is missing. Inspect: docker exec clab-ctn-ecmp-r1 vtysh -c "show ip route"' >&2
    cat "captures/${mode}-route.txt"
    exit 1
fi
uname -a > "captures/${mode}-kernel.txt"

r1pid=$(docker inspect -f '{{.State.Pid}}' "$r1")
if [[ -z "$r1pid" || "$r1pid" == "0" ]]; then echo 'FRR node PID missing'; exit 1; fi
nsenter -t "$r1pid" -n tcpdump -i eth2 -n -s 0 -U -w "$PWD/captures/${mode}-r2.pcap" 'udp and dst host 10.0.99.2 and dst port 33434' > "captures/${mode}-r2.log" 2>&1 &
cap_a=$!
nsenter -t "$r1pid" -n tcpdump -i eth3 -n -s 0 -U -w "$PWD/captures/${mode}-r3.pcap" 'udp and dst host 10.0.99.2 and dst port 33434' > "captures/${mode}-r3.log" 2>&1 &
cap_b=$!
cleanup() {
    kill -TERM "$cap_a" "$cap_b" 2>/dev/null || true
    wait "$cap_a" "$cap_b" 2>/dev/null || true
}
trap cleanup EXIT
sleep 2
if ! kill -0 "$cap_a" 2>/dev/null || ! kill -0 "$cap_b" 2>/dev/null; then
    echo 'ERROR: packet capture failed to start'; exit 1
fi
docker cp probe.py "$s:/tmp/ctn-probe.py"
docker exec "$s" sh -c "rm -f /tmp/probes-${mode}.csv"
# 12 repeated identical 5-tuples, then sweep 64 source-port values (2 each).
docker exec "$s" python /tmp/ctn-probe.py --start-port 40000 --ports 1 --count 12 --out "/tmp/probes-${mode}.csv"
docker exec "$s" python /tmp/ctn-probe.py --start-port 40000 --ports 64 --count 2 --out "/tmp/probes-${mode}.csv"
sleep 2
cleanup
trap - EXIT

docker cp "$s:/tmp/probes-${mode}.csv" "captures/${mode}-probes.csv"
docker cp analyze.py "$s:/tmp/ctn-analyze.py"
docker cp "captures/${mode}-r2.pcap" "$s:/tmp/${mode}-r2.pcap"
docker cp "captures/${mode}-r3.pcap" "$s:/tmp/${mode}-r3.pcap"
docker exec "$s" python /tmp/ctn-analyze.py --a "/tmp/${mode}-r2.pcap" --b "/tmp/${mode}-r3.pcap" | tee "captures/${mode}-summary.txt"
echo "Results: $PWD/captures/${mode}-*"
