#!/usr/bin/env bash
# health_check.sh — Quick network health probe for NOC runbooks.
# Usage: ./health_check.sh [host1] [host2] ...
# If no hosts are given, defaults to well-known DNS resolvers.

set -euo pipefail

DEFAULT_HOSTS=("8.8.8.8" "1.1.1.1" "8.8.4.4")
PING_COUNT=4
PING_TIMEOUT=2
PASS_SYMBOL="✓"
FAIL_SYMBOL="✗"
WARN_SYMBOL="⚠"
RTT_WARN_MS=100

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
RESET='\033[0m'

HOSTS=("${@:-${DEFAULT_HOSTS[@]}}")

echo -e "${CYAN}=== Network Health Check ===${RESET}"
echo "Time: $(date '+%Y-%m-%d %H:%M:%S')"
echo "Hosts: ${HOSTS[*]}"
echo "---"

pass=0
fail=0
warn=0

for host in "${HOSTS[@]}"; do
    if ping -c "$PING_COUNT" -W "$PING_TIMEOUT" "$host" &>/dev/null; then
        # Extract avg RTT from ping output
        rtt=$(ping -c "$PING_COUNT" -W "$PING_TIMEOUT" "$host" 2>/dev/null \
              | tail -1 \
              | awk -F '/' '{print $5}' \
              | cut -d'.' -f1)

        if [[ -n "$rtt" ]] && (( rtt > RTT_WARN_MS )); then
            echo -e "${YELLOW}${WARN_SYMBOL} $host — reachable but HIGH RTT: ${rtt}ms${RESET}"
            (( warn++ ))
        else
            echo -e "${GREEN}${PASS_SYMBOL} $host — OK (avg RTT: ${rtt:-?}ms)${RESET}"
            (( pass++ ))
        fi
    else
        echo -e "${RED}${FAIL_SYMBOL} $host — UNREACHABLE${RESET}"
        (( fail++ ))
    fi
done

echo "---"
echo -e "Result: ${GREEN}${pass} OK${RESET}  ${YELLOW}${warn} WARN${RESET}  ${RED}${fail} FAIL${RESET}"

if (( fail > 0 )); then
    exit 1
fi
exit 0
