"""
Core network utility functions: ICMP ping, TCP probe, traceroute,
ARP table inspection, and routing table parsing.
"""
import socket
import struct
import time
import subprocess
import platform
import re
import ipaddress
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class PingResult:
    host: str
    ip: str
    sent: int
    received: int
    rtt_min: float
    rtt_avg: float
    rtt_max: float
    packet_loss_pct: float
    timestamp: float = field(default_factory=time.time)

    @property
    def is_reachable(self) -> bool:
        return self.received > 0


@dataclass
class HopResult:
    hop: int
    address: str
    rtt_ms: float
    hostname: Optional[str] = None


@dataclass
class TCPProbeResult:
    host: str
    port: int
    reachable: bool
    connect_ms: float
    error: Optional[str] = None


def resolve(host: str) -> str:
    """Resolve hostname to IP; return as-is if already an IP."""
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        return socket.gethostbyname(host)


def ping(host: str, count: int = 4, timeout: int = 2) -> PingResult:
    """
    Run a platform-native ping and parse results.
    Returns structured PingResult with RTT stats and packet loss.
    """
    ip = resolve(host)
    os_name = platform.system().lower()

    if os_name == "windows":
        cmd = ["ping", "-n", str(count), "-w", str(timeout * 1000), ip]
    else:
        cmd = ["ping", "-c", str(count), "-W", str(timeout), ip]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout * count + 5,
        )
        output = result.stdout + result.stderr
    except subprocess.TimeoutExpired:
        return PingResult(host, ip, count, 0, 0, 0, 0, 100.0)

    return _parse_ping_output(host, ip, output, count, os_name)


def _parse_ping_output(
    host: str, ip: str, output: str, sent: int, os_name: str
) -> PingResult:
    received = 0
    rtt_min = rtt_avg = rtt_max = 0.0

    if os_name == "windows":
        recv_match = re.search(r"Received = (\d+)", output)
        rtt_match = re.search(
            r"Minimum = (\d+)ms, Maximum = (\d+)ms, Average = (\d+)ms", output
        )
        if recv_match:
            received = int(recv_match.group(1))
        if rtt_match:
            rtt_min = float(rtt_match.group(1))
            rtt_max = float(rtt_match.group(2))
            rtt_avg = float(rtt_match.group(3))
    else:
        recv_match = re.search(r"(\d+) received", output)
        rtt_match = re.search(
            r"rtt min/avg/max/mdev = ([\d.]+)/([\d.]+)/([\d.]+)", output
        )
        if recv_match:
            received = int(recv_match.group(1))
        if rtt_match:
            rtt_min = float(rtt_match.group(1))
            rtt_avg = float(rtt_match.group(2))
            rtt_max = float(rtt_match.group(3))

    loss_pct = ((sent - received) / sent) * 100 if sent > 0 else 100.0
    return PingResult(host, ip, sent, received, rtt_min, rtt_avg, rtt_max, loss_pct)


def tcp_probe(host: str, port: int, timeout: float = 2.0) -> TCPProbeResult:
    """
    Attempt a TCP SYN-ACK handshake to check port reachability.
    Useful for verifying service availability without ICMP.
    """
    ip = resolve(host)
    start = time.perf_counter()
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            elapsed_ms = (time.perf_counter() - start) * 1000
            return TCPProbeResult(host, port, True, round(elapsed_ms, 2))
    except (socket.timeout, ConnectionRefusedError, OSError) as e:
        elapsed_ms = (time.perf_counter() - start) * 1000
        return TCPProbeResult(host, port, False, round(elapsed_ms, 2), str(e))


def traceroute(host: str, max_hops: int = 20, timeout: int = 2) -> list[HopResult]:
    """
    Perform a traceroute using platform-native tools.
    Maps each hop's IP, RTT, and reverse-DNS hostname.
    """
    ip = resolve(host)
    os_name = platform.system().lower()

    if os_name == "windows":
        cmd = ["tracert", "-h", str(max_hops), "-w", str(timeout * 1000), ip]
    else:
        cmd = ["traceroute", "-m", str(max_hops), "-w", str(timeout), ip]

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=60
        )
        return _parse_traceroute(result.stdout, os_name)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return []


def _parse_traceroute(output: str, os_name: str) -> list[HopResult]:
    hops = []
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue

        # Match lines starting with a hop number
        hop_match = re.match(r"^\s*(\d+)", line)
        if not hop_match:
            continue

        hop_num = int(hop_match.group(1))
        ip_match = re.search(
            r"(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})", line
        )
        if not ip_match:
            continue

        ip_addr = ip_match.group(1)
        rtt_match = re.search(r"([\d.]+)\s*ms", line)
        rtt = float(rtt_match.group(1)) if rtt_match else 0.0

        hostname = None
        hostname_match = re.search(r"([a-zA-Z0-9\-\.]+)\s+\(", line)
        if hostname_match:
            hostname = hostname_match.group(1)

        hops.append(HopResult(hop_num, ip_addr, rtt, hostname))

    return hops


def get_arp_table() -> list[dict]:
    """
    Parse the system ARP cache.
    Returns list of {ip, mac, interface, type} dicts.
    Useful for L2 neighbor discovery and anomaly detection.
    """
    os_name = platform.system().lower()
    entries = []

    try:
        if os_name == "windows":
            result = subprocess.run(
                ["arp", "-a"], capture_output=True, text=True
            )
            for line in result.stdout.splitlines():
                match = re.match(
                    r"\s+([\d.]+)\s+([\w-]+)\s+(\w+)", line
                )
                if match:
                    entries.append({
                        "ip": match.group(1),
                        "mac": match.group(2),
                        "type": match.group(3),
                        "interface": "N/A",
                    })
        else:
            result = subprocess.run(
                ["arp", "-n"], capture_output=True, text=True
            )
            for line in result.stdout.splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 3:
                    entries.append({
                        "ip": parts[0],
                        "mac": parts[2],
                        "type": parts[1] if len(parts) > 4 else "ether",
                        "interface": parts[-1] if len(parts) > 4 else "N/A",
                    })
    except FileNotFoundError:
        pass

    return entries


def get_routing_table() -> list[dict]:
    """
    Parse the kernel routing table.
    Returns list of {destination, gateway, netmask, flags, interface} dicts.
    """
    os_name = platform.system().lower()
    routes = []

    try:
        if os_name == "windows":
            result = subprocess.run(
                ["route", "print"], capture_output=True, text=True
            )
            for line in result.stdout.splitlines():
                match = re.match(
                    r"\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+(\d+)", line
                )
                if match:
                    routes.append({
                        "destination": match.group(1),
                        "netmask": match.group(2),
                        "gateway": match.group(3),
                        "interface": match.group(4),
                        "metric": match.group(5),
                    })
        else:
            result = subprocess.run(
                ["route", "-n"], capture_output=True, text=True
            )
            for line in result.stdout.splitlines()[2:]:
                parts = line.split()
                if len(parts) >= 8:
                    routes.append({
                        "destination": parts[0],
                        "gateway": parts[1],
                        "netmask": parts[2],
                        "flags": parts[3],
                        "interface": parts[7],
                    })
    except FileNotFoundError:
        pass

    return routes


def subnet_info(cidr: str) -> dict:
    """
    Given a CIDR block, return network details:
    network address, broadcast, usable host range, prefix length.
    """
    net = ipaddress.ip_network(cidr, strict=False)
    hosts = list(net.hosts())
    return {
        "network": str(net.network_address),
        "broadcast": str(net.broadcast_address),
        "prefix_len": net.prefixlen,
        "netmask": str(net.netmask),
        "host_count": net.num_addresses - 2,
        "first_host": str(hosts[0]) if hosts else "N/A",
        "last_host": str(hosts[-1]) if hosts else "N/A",
        "is_private": net.is_private,
    }
