#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
set -x
containerlab inspect -t ctn-ecmp.clab.yml
docker exec clab-ctn-ecmp-r1 vtysh -c 'show ip route 10.0.99.2/32'
docker exec clab-ctn-ecmp-r1 ip -4 route show 10.0.99.2/32
docker exec clab-ctn-ecmp-r1 sysctl net.ipv4.ip_forward net.ipv4.fib_multipath_hash_policy
docker exec clab-ctn-ecmp-s ip -4 route get 10.0.99.2
docker exec clab-ctn-ecmp-s ping -c 3 -W 1 10.0.99.2
