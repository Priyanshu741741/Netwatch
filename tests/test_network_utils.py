"""
Unit tests for network_utils.py — uses mocking to avoid real network calls.
Tests focus on parsing logic and data structures (deterministic, fast, CI-friendly).
"""
import sys
import os
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from network_utils import (
    _parse_ping_output,
    _parse_traceroute,
    subnet_info,
    PingResult,
    HopResult,
)


LINUX_PING_OUTPUT = """
PING 8.8.8.8 (8.8.8.8) 56(84) bytes of data.
64 bytes from 8.8.8.8: icmp_seq=1 ttl=113 time=12.3 ms
64 bytes from 8.8.8.8: icmp_seq=2 ttl=113 time=11.8 ms
64 bytes from 8.8.8.8: icmp_seq=3 ttl=113 time=13.1 ms
64 bytes from 8.8.8.8: icmp_seq=4 ttl=113 time=12.0 ms

--- 8.8.8.8 ping statistics ---
4 packets transmitted, 4 received, 0% packet loss, time 3004ms
rtt min/avg/max/mdev = 11.800/12.300/13.100/0.483 ms
"""

WINDOWS_PING_OUTPUT = """
Pinging 8.8.8.8 with 32 bytes of data:
Reply from 8.8.8.8: bytes=32 time=13ms TTL=113
Reply from 8.8.8.8: bytes=32 time=12ms TTL=113
Reply from 8.8.8.8: bytes=32 time=14ms TTL=113
Reply from 8.8.8.8: bytes=32 time=11ms TTL=113

Ping statistics for 8.8.8.8:
    Packets: Sent = 4, Received = 4, Lost = 0 (0% loss),
Approximate round trip times in milli-seconds:
    Minimum = 11ms, Maximum = 14ms, Average = 12ms
"""

LINUX_TRACEROUTE_OUTPUT = """
traceroute to 8.8.8.8 (8.8.8.8), 15 hops max, 60 byte packets
 1  192.168.1.1 (192.168.1.1)  1.234 ms
 2  10.0.0.1 (10.0.0.1)  4.567 ms
 3  172.16.0.1 (edge.isp.net (172.16.0.1))  8.901 ms
 4  8.8.8.8 (8.8.8.8)  12.345 ms
"""


class TestPingParsing(unittest.TestCase):

    def test_linux_full_output(self):
        result = _parse_ping_output("8.8.8.8", "8.8.8.8", LINUX_PING_OUTPUT, 4, "linux")
        self.assertEqual(result.received, 4)
        self.assertAlmostEqual(result.rtt_avg, 12.3)
        self.assertAlmostEqual(result.rtt_min, 11.8)
        self.assertAlmostEqual(result.rtt_max, 13.1)
        self.assertAlmostEqual(result.packet_loss_pct, 0.0)
        self.assertTrue(result.is_reachable)

    def test_windows_full_output(self):
        result = _parse_ping_output("8.8.8.8", "8.8.8.8", WINDOWS_PING_OUTPUT, 4, "windows")
        self.assertEqual(result.received, 4)
        self.assertAlmostEqual(result.rtt_avg, 12.0)
        self.assertAlmostEqual(result.rtt_min, 11.0)
        self.assertAlmostEqual(result.rtt_max, 14.0)
        self.assertAlmostEqual(result.packet_loss_pct, 0.0)
        self.assertTrue(result.is_reachable)

    def test_100pct_loss(self):
        dead_output = "4 packets transmitted, 0 received, 100% packet loss"
        result = _parse_ping_output("192.0.2.1", "192.0.2.1", dead_output, 4, "linux")
        self.assertEqual(result.received, 0)
        self.assertAlmostEqual(result.packet_loss_pct, 100.0)
        self.assertFalse(result.is_reachable)

    def test_partial_loss(self):
        partial_output = (
            "4 packets transmitted, 2 received, 50% packet loss\n"
            "rtt min/avg/max/mdev = 5.000/7.500/10.000/2.500 ms"
        )
        result = _parse_ping_output("10.0.0.1", "10.0.0.1", partial_output, 4, "linux")
        self.assertEqual(result.received, 2)
        self.assertAlmostEqual(result.packet_loss_pct, 50.0)

    def test_empty_output_is_unreachable(self):
        result = _parse_ping_output("1.2.3.4", "1.2.3.4", "", 4, "linux")
        self.assertFalse(result.is_reachable)
        self.assertAlmostEqual(result.packet_loss_pct, 100.0)


class TestTracerouteParsing(unittest.TestCase):

    def test_linux_traceroute(self):
        hops = _parse_traceroute(LINUX_TRACEROUTE_OUTPUT, "linux")
        self.assertEqual(len(hops), 4)
        self.assertEqual(hops[0].address, "192.168.1.1")
        self.assertEqual(hops[0].hop, 1)
        self.assertAlmostEqual(hops[0].rtt_ms, 1.234)
        self.assertEqual(hops[-1].address, "8.8.8.8")

    def test_empty_output(self):
        hops = _parse_traceroute("", "linux")
        self.assertEqual(hops, [])

    def test_star_hops_skipped(self):
        star_output = " 1  192.168.1.1 (192.168.1.1)  1.234 ms\n 2  * * *\n 3  8.8.8.8 (8.8.8.8) 10.0 ms"
        hops = _parse_traceroute(star_output, "linux")
        ips = [h.address for h in hops]
        self.assertNotIn("*", ips)
        self.assertEqual(len(hops), 2)


class TestSubnetInfo(unittest.TestCase):

    def test_class_c(self):
        info = subnet_info("192.168.1.0/24")
        self.assertEqual(info["network"], "192.168.1.0")
        self.assertEqual(info["broadcast"], "192.168.1.255")
        self.assertEqual(info["host_count"], 254)
        self.assertEqual(info["first_host"], "192.168.1.1")
        self.assertEqual(info["last_host"], "192.168.1.254")
        self.assertTrue(info["is_private"])

    def test_slash_30(self):
        info = subnet_info("10.0.0.0/30")
        self.assertEqual(info["host_count"], 2)
        self.assertEqual(info["first_host"], "10.0.0.1")
        self.assertEqual(info["last_host"], "10.0.0.2")

    def test_public_prefix(self):
        info = subnet_info("8.8.8.0/24")
        self.assertFalse(info["is_private"])

    def test_prefix_len(self):
        info = subnet_info("172.16.0.0/16")
        self.assertEqual(info["prefix_len"], 16)
        self.assertEqual(info["netmask"], "255.255.0.0")


if __name__ == "__main__":
    unittest.main(verbosity=2)
