"""
Network topology discovery and ASCII visualization.
Runs traceroutes to all configured hosts and builds a hop-graph,
then renders it as an ASCII tree in the terminal.
"""
import socket
import ipaddress
from dataclasses import dataclass, field
from typing import Optional
import yaml

from network_utils import traceroute, HopResult, resolve


@dataclass
class TopoNode:
    ip: str
    hostname: Optional[str] = None
    hop_index: int = 0
    children: list["TopoNode"] = field(default_factory=list)

    @property
    def label(self) -> str:
        return self.hostname or self.ip


class TopologyMapper:
    """
    Discovers network paths from this host to all configured destinations
    and builds a shared prefix tree of hops.
    """

    def __init__(self, config_path: str):
        with open(config_path) as f:
            raw = yaml.safe_load(f)
        self._targets = [h["address"] for h in raw["hosts"]]
        self._root = TopoNode(ip="localhost", hostname=socket.gethostname(), hop_index=0)

    def discover(self, max_hops: int = 15) -> TopoNode:
        """Run traceroutes and merge paths into a trie (shared-prefix tree)."""
        for target in self._targets:
            try:
                ip = resolve(target)
                hops = traceroute(ip, max_hops=max_hops)
                self._merge_path(hops, target)
            except Exception:
                pass
        return self._root

    def _merge_path(self, hops: list[HopResult], destination: str) -> None:
        current = self._root
        for hop in hops:
            existing = next(
                (c for c in current.children if c.ip == hop.address), None
            )
            if existing:
                current = existing
            else:
                node = TopoNode(
                    ip=hop.address,
                    hostname=hop.hostname,
                    hop_index=hop.hop,
                )
                current.children.append(node)
                current = node

    def render_ascii(self, node: Optional[TopoNode] = None, prefix: str = "", is_last: bool = True) -> list[str]:
        """Render the topology tree as ASCII art lines."""
        if node is None:
            node = self._root

        connector = "└── " if is_last else "├── "
        lines = [f"{prefix}{connector}[{node.hop_index}] {node.label} ({node.ip})"]

        child_prefix = prefix + ("    " if is_last else "│   ")
        for i, child in enumerate(node.children):
            is_last_child = i == len(node.children) - 1
            lines.extend(self.render_ascii(child, child_prefix, is_last_child))

        return lines

    def print_topology(self) -> None:
        root = self.discover()
        print(f"\nNetwork Topology from {root.label}")
        print("=" * 50)
        for child in root.children:
            for line in self.render_ascii(child, is_last=(child == root.children[-1])):
                print(line)
        print()

    @staticmethod
    def summarize_subnet(cidr: str) -> None:
        """Print a subnet summary: range, hosts, broadcast."""
        net = ipaddress.ip_network(cidr, strict=False)
        hosts = list(net.hosts())
        print(f"\nSubnet: {cidr}")
        print(f"  Network:   {net.network_address}")
        print(f"  Broadcast: {net.broadcast_address}")
        print(f"  Hosts:     {len(hosts)}")
        if hosts:
            print(f"  Range:     {hosts[0]} – {hosts[-1]}")
        print(f"  Private:   {net.is_private}")
