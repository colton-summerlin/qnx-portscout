#!/bin/sh
# Build the QNX version for both QNX 8.0 targets. Needs the free QNX Everywhere SDP:
#   source ~/qnx800/qnxsdp-env.sh
set -e
[ -n "$QNX_HOST" ] || { echo "source qnxsdp-env.sh first"; exit 1; }
for t in x86_64 aarch64le; do qcc -Vgcc_nto$t -O2 -Wall -o sensor_loop_qnx.$t sensor_loop_qnx.c; echo "built sensor_loop_qnx.$t"; done
