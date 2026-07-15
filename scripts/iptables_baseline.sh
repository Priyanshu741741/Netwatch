#!/usr/bin/env bash
# iptables_baseline.sh — Apply a minimal, secure iptables ruleset for a
# network monitoring node. Allows SSH, ICMP, established flows; drops all else.
# Run as root. Always backs up existing rules first.
#
# Demonstrates core IPTables concepts relevant to network operations:
# stateful tracking, ICMP rate-limiting, logging, and default-deny.

set -euo pipefail

BACKUP_FILE="/etc/iptables/rules.v4.backup.$(date +%Y%m%d_%H%M%S)"
ALLOW_SSH_FROM="${ALLOW_SSH_FROM:-0.0.0.0/0}"  # Restrict via env for security

if [[ $EUID -ne 0 ]]; then
    echo "ERROR: This script must be run as root." >&2
    exit 1
fi

echo "[*] Backing up current rules to $BACKUP_FILE"
mkdir -p /etc/iptables
iptables-save > "$BACKUP_FILE" || true

echo "[*] Flushing existing rules"
iptables -F
iptables -X
iptables -t nat -F
iptables -t mangle -F

echo "[*] Setting default policies: DROP INPUT/FORWARD, ACCEPT OUTPUT"
iptables -P INPUT DROP
iptables -P FORWARD DROP
iptables -P OUTPUT ACCEPT

echo "[*] Allow loopback"
iptables -A INPUT -i lo -j ACCEPT

echo "[*] Allow established and related connections (stateful)"
iptables -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT

echo "[*] Allow SSH from $ALLOW_SSH_FROM"
iptables -A INPUT -p tcp --dport 22 -s "$ALLOW_SSH_FROM" \
    -m conntrack --ctstate NEW \
    -j ACCEPT

echo "[*] Allow ICMP echo-request (rate-limited to 10/s to prevent flood)"
iptables -A INPUT -p icmp --icmp-type echo-request \
    -m limit --limit 10/second --limit-burst 20 \
    -j ACCEPT

echo "[*] Allow ICMP echo-reply"
iptables -A INPUT -p icmp --icmp-type echo-reply -j ACCEPT

echo "[*] Allow ICMP destination-unreachable (needed for PMTUD)"
iptables -A INPUT -p icmp --icmp-type destination-unreachable -j ACCEPT

echo "[*] Allow ICMP time-exceeded (traceroute responses)"
iptables -A INPUT -p icmp --icmp-type time-exceeded -j ACCEPT

echo "[*] Log and drop everything else (rate-limited to avoid log flood)"
iptables -A INPUT -m limit --limit 5/min \
    -j LOG --log-prefix "iptables-drop: " --log-level 4
iptables -A INPUT -j DROP

echo "[*] Saving rules"
iptables-save > /etc/iptables/rules.v4

echo "[+] Done. Active ruleset:"
iptables -L -v --line-numbers
