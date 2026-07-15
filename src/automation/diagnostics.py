"""
Automated diagnostic runbook.
When a host is marked DOWN or DEGRADED, this module runs a structured
investigation sequence and produces a human-readable incident report.
"""
import time
from dataclasses import dataclass, field
from typing import Optional
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from network_utils import ping, tcp_probe, traceroute, get_arp_table, resolve


COMMON_PORTS = [22, 80, 443, 8080]


@dataclass
class DiagnosticReport:
    host: str
    timestamp: float = field(default_factory=time.time)
    icmp_reachable: bool = False
    icmp_rtt_ms: float = 0.0
    tcp_results: list[dict] = field(default_factory=list)
    traceroute_hops: list[dict] = field(default_factory=list)
    arp_entry: Optional[dict] = None
    likely_cause: str = "Unknown"
    recommendations: list[str] = field(default_factory=list)

    def render(self) -> str:
        lines = [
            f"=== Diagnostic Report: {self.host} ===",
            f"Timestamp:    {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self.timestamp))}",
            f"ICMP:         {'REACHABLE' if self.icmp_reachable else 'UNREACHABLE'} "
            + (f"({self.icmp_rtt_ms:.1f}ms)" if self.icmp_reachable else ""),
            "",
            "TCP Port Probes:",
        ]
        for t in self.tcp_results:
            state = "OPEN" if t["reachable"] else "CLOSED/FILTERED"
            lines.append(f"  :{t['port']:<6} {state:<18} {t['rtt_ms']:.1f}ms")

        lines += ["", "Traceroute Path:"]
        if self.traceroute_hops:
            for h in self.traceroute_hops:
                lines.append(f"  {h['hop']:>2}. {h['address']:<18} {h['rtt_ms']:.1f}ms")
        else:
            lines.append("  (no path data — host may be unreachable)")

        if self.arp_entry:
            lines += [
                "",
                "ARP Cache Entry:",
                f"  IP:  {self.arp_entry['ip']}",
                f"  MAC: {self.arp_entry['mac']}",
            ]

        lines += [
            "",
            f"Likely Cause:  {self.likely_cause}",
            "",
            "Recommendations:",
        ]
        for rec in self.recommendations:
            lines.append(f"  • {rec}")

        return "\n".join(lines)


def run_diagnostics(host: str, ports: Optional[list[int]] = None) -> DiagnosticReport:
    """
    Execute a structured diagnostic sequence against a host:
    1. ICMP reachability
    2. TCP port probes
    3. Traceroute path analysis
    4. ARP table lookup
    5. Root-cause inference
    """
    if ports is None:
        ports = COMMON_PORTS

    report = DiagnosticReport(host=host)

    # Step 1: ICMP
    ping_result = ping(host, count=4, timeout=2)
    report.icmp_reachable = ping_result.is_reachable
    report.icmp_rtt_ms = ping_result.rtt_avg

    # Step 2: TCP probes
    for port in ports:
        result = tcp_probe(host, port, timeout=2)
        report.tcp_results.append({
            "port": port,
            "reachable": result.reachable,
            "rtt_ms": result.connect_ms,
        })

    # Step 3: Traceroute
    hops = traceroute(host, max_hops=15, timeout=2)
    report.traceroute_hops = [
        {"hop": h.hop, "address": h.address, "rtt_ms": h.rtt_ms}
        for h in hops
    ]

    # Step 4: ARP lookup
    try:
        ip = resolve(host)
        arp = get_arp_table()
        report.arp_entry = next((e for e in arp if e["ip"] == ip), None)
    except Exception:
        pass

    # Step 5: Root-cause inference
    tcp_open = any(t["reachable"] for t in report.tcp_results)

    if report.icmp_reachable and tcp_open:
        report.likely_cause = "Host is UP — issue may be transient or resolved"
        report.recommendations = ["Monitor for recurrence", "Check application-layer logs"]
    elif report.icmp_reachable and not tcp_open:
        report.likely_cause = "Host reachable but all probed ports closed/filtered"
        report.recommendations = [
            "Verify firewall rules (iptables / security groups)",
            "Check if the service process is running",
            f"Confirm expected ports — probed: {ports}",
        ]
    elif not report.icmp_reachable and report.traceroute_hops:
        last_hop = report.traceroute_hops[-1]["address"]
        report.likely_cause = f"ICMP blocked or host down; last traceroute hop: {last_hop}"
        report.recommendations = [
            f"Investigate router/switch at {last_hop}",
            "Check ICMP rate-limit / firewall rules at destination",
            "Verify physical link / interface state",
        ]
    else:
        report.likely_cause = "Host completely unreachable — possible link failure or BGP blackhole"
        report.recommendations = [
            "Check upstream router ARP and BGP peering",
            "Verify interface status on last-known good hop",
            "Check for maintenance window or planned outage",
        ]

    return report
