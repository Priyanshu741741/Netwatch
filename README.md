# Netwatch

A real-time network monitoring and automation toolkit built to demonstrate core NOC (Network Operations Center) competencies: continuous host monitoring, ICMP/TCP probing, traceroute path analysis, ARP inspection, automated diagnostics, and maintenance window management.

Built as a portfolio project for Google's **Network Operations Residency Program (NORP)**.

---

## Features

| Capability | Details |
|---|---|
| **Live dashboard** | Rich terminal UI with per-host status, RTT sparklines, packet-loss %, uptime %, and alert feed |
| **Parallel polling** | Thread-per-host polling engine with configurable interval and ring-buffer history |
| **TCP port probing** | SYN-ACK reachability check independent of ICMP (useful when ping is filtered) |
| **Traceroute** | Path discovery with hop-by-hop RTT and reverse-DNS |
| **ARP table inspection** | L2 neighbor cache parsing — useful for L2 anomaly detection |
| **Routing table parser** | Extracts destination/gateway/interface from the kernel routing table |
| **Subnet calculator** | CIDR → network/broadcast/host-range/host-count |
| **Automated diagnostics** | Structured incident runbook: ICMP → TCP → traceroute → ARP → root-cause inference |
| **Maintenance windows** | Persisted windows that suppress alerts and trigger post-window health checks |
| **IPTables baseline** | Hardened firewall script with stateful tracking, ICMP rate-limiting, and logging |

---

## Architecture

```
network-ops-dashboard/
├── main.py                        # CLI entry point (argparse)
├── config/
│   └── hosts.yaml                 # Host fleet, alert thresholds, topology config
├── src/
│   ├── network_utils.py           # ICMP ping, TCP probe, traceroute, ARP, routing, subnet
│   ├── monitor.py                 # Polling engine — threaded, ring-buffer, alert callbacks
│   ├── dashboard.py               # Rich terminal dashboard (live refresh)
│   ├── topology.py                # Traceroute → trie → ASCII topology tree
│   └── automation/
│       ├── diagnostics.py         # Automated incident investigation runbook
│       └── maintenance.py         # Maintenance window manager with expiry watcher
├── scripts/
│   ├── health_check.sh            # Bash NOC health check script
│   └── iptables_baseline.sh       # Secure iptables ruleset for monitoring nodes
└── tests/
    └── test_network_utils.py      # Unit tests (mock-based, CI-friendly)
```

---

## Quickstart

```bash
# Install dependencies
pip install -r requirements.txt

# Live dashboard (polls all hosts in config/hosts.yaml)
python main.py monitor

# Automated diagnostics on a host
python main.py diagnose 8.8.8.8
python main.py diagnose github.com --ports 22,80,443

# Network topology (traceroute trie)
python main.py topology

# ARP cache
python main.py arp

# Routing table
python main.py route

# Subnet calculator
python main.py subnet 10.0.0.0/22
python main.py subnet 192.168.1.0/24

# Run unit tests
python -m pytest tests/ -v

# Shell health check
bash scripts/health_check.sh 8.8.8.8 1.1.1.1 192.168.1.1
```

---

## Dashboard Screenshot

```
╭─────────────────────── Network Operations Dashboard ───────────────────────╮
│ [19:42:01]  Hosts: 7  UP: 5  DOWN: 1  DEGRADED: 1  Fleet avg RTT: 14.2ms  │
╰────────────────────────────────────────────────────────────────────────────╯
╭──────────┬──────────────────────────┬──────────────────┬────────┬──────────╮
│ Status   │ Host                     │ Address          │ RTT ms │ Loss %   │
├──────────┼──────────────────────────┼──────────────────┼────────┼──────────┤
│ ● DOWN   │ Default Gateway          │ 192.168.1.1      │   —    │ 100%     │
│ ● DEGRAD │ Google DNS Primary       │ 8.8.8.8          │ 210.4  │   0%     │
│ ● UP     │ Google DNS Secondary     │ 8.8.4.4          │  11.8  │   0%     │
│ ● UP     │ Cloudflare DNS           │ 1.1.1.1          │   9.2  │   0%     │
│ ● UP     │ Google Public            │ google.com       │  12.1  │   0%     │
╰──────────┴──────────────────────────┴──────────────────┴────────┴──────────╯
╭──────────────────────────── Recent Alerts ─────────────────────────────────╮
│ [19:41:58] ALERT [Default Gateway 192.168.1.1]: host unreachable           │
│ [19:42:00] ALERT [Google DNS Primary 8.8.8.8]: latency 210.4ms / loss 0%  │
╰────────────────────────────────────────────────────────────────────────────╯
```

---

## Diagnostic Report Example

```
=== Diagnostic Report: github.com ===
Timestamp:    2026-07-15 19:42:35
ICMP:         REACHABLE (14.2ms)

TCP Port Probes:
  :22     OPEN               13.8ms
  :80     OPEN               12.1ms
  :443    OPEN               12.9ms
  :8080   CLOSED/FILTERED    2001.0ms

Traceroute Path:
   1. 192.168.1.1         1.2ms
   2. 10.20.0.1           4.5ms
   3. 103.21.244.1        9.8ms
   4. 140.82.121.4        14.2ms

Likely Cause:  Host is UP — issue may be transient or resolved
Recommendations:
  • Monitor for recurrence
  • Check application-layer logs
```

---

## Networking Concepts Demonstrated

- **TCP/IP**: raw socket probing (ICMP via subprocess), TCP SYN-ACK handshake via `socket.create_connection`
- **ARP**: L2 neighbor table parsing, MAC-IP binding inspection
- **Routing**: kernel routing table extraction and display (cross-platform)
- **IP subnetting**: CIDR decomposition using Python's `ipaddress` module
- **IPTables**: stateful firewall rules, ICMP rate-limiting, connection tracking, default-deny
- **Traceroute**: TTL-based path discovery, hop-trie construction
- **Monitoring at scale**: thread-per-host polling, ring-buffer history, alert state machine

---

## Configuration

Edit `config/hosts.yaml` to add hosts, adjust thresholds, or change polling intervals:

```yaml
monitors:
  interval_seconds: 5        # Poll every 5 seconds
  alert_threshold_ms: 200    # Alert if RTT exceeds 200ms
  packet_loss_threshold_pct: 10

hosts:
  - name: My Router
    address: 192.168.1.1
    group: infra
    critical: true
```

---

## Tech Stack

- **Python 3.11+** — core monitoring engine, network utilities, diagnostics
- **Rich** — terminal dashboard with live refresh
- **PyYAML** — configuration management
- **Bash** — NOC health check script and iptables hardening
- **`ipaddress`, `socket`, `subprocess`** — stdlib networking primitives
- **`threading`** — concurrent host polling with thread-safe ring buffers
- **`unittest` / `pytest`** — mock-based unit tests for parsing logic

---

## Running Tests

```bash
pip install pytest
python -m pytest tests/ -v
```

Tests cover:
- Linux and Windows ping output parsing
- 100% / partial / zero packet loss scenarios
- Traceroute hop parsing with star (`* * *`) hop handling
- Subnet calculations for /24, /30, /16, and public prefixes
