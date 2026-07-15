#!/usr/bin/env python3
"""
Netwatch — entry point.
Commands:
  monitor   Start the live terminal dashboard
  diagnose  Run automated diagnostics against a host
  topology  Discover and print the network topology
  arp       Show the ARP table
  route     Show the routing table
  subnet    Summarize a CIDR block
"""
import argparse
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config", "hosts.yaml")


def cmd_monitor(_args) -> None:
    from dashboard import run_dashboard
    run_dashboard(CONFIG_PATH)


def cmd_diagnose(args) -> None:
    from automation.diagnostics import run_diagnostics
    ports = [int(p) for p in args.ports.split(",")] if args.ports else None
    print(f"Running diagnostics for {args.host} ...")
    report = run_diagnostics(args.host, ports)
    print(report.render())


def cmd_topology(_args) -> None:
    from topology import TopologyMapper
    mapper = TopologyMapper(CONFIG_PATH)
    mapper.print_topology()


def cmd_arp(_args) -> None:
    from network_utils import get_arp_table
    entries = get_arp_table()
    if not entries:
        print("No ARP entries found (or unsupported platform).")
        return
    print(f"{'IP Address':<20} {'MAC Address':<20} {'Type':<12} {'Interface'}")
    print("-" * 65)
    for e in entries:
        print(f"{e['ip']:<20} {e['mac']:<20} {e['type']:<12} {e['interface']}")


def cmd_route(_args) -> None:
    from network_utils import get_routing_table
    routes = get_routing_table()
    if not routes:
        print("No routes found (or unsupported platform).")
        return
    print(f"{'Destination':<18} {'Gateway':<18} {'Netmask/Flags':<18} {'Interface'}")
    print("-" * 72)
    for r in routes:
        netmask = r.get("netmask") or r.get("flags", "")
        print(f"{r['destination']:<18} {r['gateway']:<18} {netmask:<18} {r['interface']}")


def cmd_subnet(args) -> None:
    from network_utils import subnet_info
    info = subnet_info(args.cidr)
    print(f"\nSubnet Analysis: {args.cidr}")
    print(f"  Network Address : {info['network']}")
    print(f"  Broadcast       : {info['broadcast']}")
    print(f"  Netmask         : {info['netmask']} (/{info['prefix_len']})")
    print(f"  Usable Hosts    : {info['host_count']}")
    print(f"  Host Range      : {info['first_host']} – {info['last_host']}")
    print(f"  Private Block   : {info['is_private']}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Netwatch — Network Operations Dashboard",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("monitor", help="Start the live terminal dashboard")

    diag_p = sub.add_parser("diagnose", help="Run automated diagnostics on a host")
    diag_p.add_argument("host", help="Hostname or IP address")
    diag_p.add_argument("--ports", help="Comma-separated ports to probe (default: 22,80,443,8080)")

    sub.add_parser("topology", help="Discover and print the network topology")
    sub.add_parser("arp", help="Show the ARP table")
    sub.add_parser("route", help="Show the routing table")

    sub_p = sub.add_parser("subnet", help="Summarize a CIDR block")
    sub_p.add_argument("cidr", help="CIDR notation, e.g. 192.168.1.0/24")

    args = parser.parse_args()
    dispatch = {
        "monitor": cmd_monitor,
        "diagnose": cmd_diagnose,
        "topology": cmd_topology,
        "arp": cmd_arp,
        "route": cmd_route,
        "subnet": cmd_subnet,
    }
    dispatch[args.command](args)


if __name__ == "__main__":
    main()
