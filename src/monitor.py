"""
Monitoring engine: polls hosts in parallel, stores results in a ring buffer,
and triggers alerts when thresholds are breached.
"""
import time
import threading
import collections
import logging
from dataclasses import dataclass, field
from typing import Callable, Optional
import yaml

from network_utils import ping, PingResult

logger = logging.getLogger(__name__)

# Ring buffer depth — keeps last N samples per host
HISTORY_DEPTH = 60


@dataclass
class HostConfig:
    name: str
    address: str
    group: str
    critical: bool = False


@dataclass
class MonitorConfig:
    interval_seconds: int
    alert_threshold_ms: float
    packet_loss_threshold_pct: float


@dataclass
class HostStatus:
    config: HostConfig
    history: collections.deque = field(
        default_factory=lambda: collections.deque(maxlen=HISTORY_DEPTH)
    )
    last_result: Optional[PingResult] = None
    alert_active: bool = False

    @property
    def avg_rtt(self) -> float:
        valid = [r.rtt_avg for r in self.history if r.rtt_avg > 0]
        return sum(valid) / len(valid) if valid else 0.0

    @property
    def uptime_pct(self) -> float:
        if not self.history:
            return 100.0
        reachable = sum(1 for r in self.history if r.is_reachable)
        return (reachable / len(self.history)) * 100

    @property
    def current_loss_pct(self) -> float:
        return self.last_result.packet_loss_pct if self.last_result else 0.0

    @property
    def status_label(self) -> str:
        if not self.last_result:
            return "UNKNOWN"
        if not self.last_result.is_reachable:
            return "DOWN"
        if self.alert_active:
            return "DEGRADED"
        return "UP"


class NetworkMonitor:
    """
    Polls a fleet of hosts on a configurable interval using a thread pool.
    Stores per-host ring-buffered history and fires alert callbacks on threshold breach.
    """

    def __init__(self, config_path: str):
        self._config, self._hosts = self._load_config(config_path)
        self._statuses: dict[str, HostStatus] = {
            h.address: HostStatus(h) for h in self._hosts
        }
        self._alert_callbacks: list[Callable[[HostStatus, str], None]] = []
        self._lock = threading.RLock()
        self._running = False
        self._threads: list[threading.Thread] = []

    def _load_config(
        self, path: str
    ) -> tuple[MonitorConfig, list[HostConfig]]:
        with open(path) as f:
            raw = yaml.safe_load(f)

        mon = raw["monitors"]
        cfg = MonitorConfig(
            interval_seconds=mon["interval_seconds"],
            alert_threshold_ms=mon["alert_threshold_ms"],
            packet_loss_threshold_pct=mon["packet_loss_threshold_pct"],
        )
        hosts = [
            HostConfig(
                name=h["name"],
                address=h["address"],
                group=h["group"],
                critical=h.get("critical", False),
            )
            for h in raw["hosts"]
        ]
        return cfg, hosts

    def register_alert_callback(
        self, cb: Callable[[HostStatus, str], None]
    ) -> None:
        self._alert_callbacks.append(cb)

    def _fire_alerts(self, status: HostStatus, message: str) -> None:
        for cb in self._alert_callbacks:
            try:
                cb(status, message)
            except Exception:
                logger.exception("Alert callback raised an exception")

    def _poll_host(self, host: HostConfig) -> None:
        """Ping host, update status, evaluate alert conditions."""
        result = ping(host.address, count=3, timeout=2)

        with self._lock:
            status = self._statuses[host.address]
            status.last_result = result
            status.history.append(result)

            was_alert = status.alert_active
            latency_breach = result.rtt_avg > self._config.alert_threshold_ms
            loss_breach = (
                result.packet_loss_pct
                > self._config.packet_loss_threshold_pct
            )
            status.alert_active = latency_breach or loss_breach or not result.is_reachable

            if status.alert_active and not was_alert:
                reason = (
                    "host unreachable"
                    if not result.is_reachable
                    else f"latency {result.rtt_avg:.1f}ms / loss {result.packet_loss_pct:.0f}%"
                )
                msg = f"ALERT [{host.name} {host.address}]: {reason}"
                logger.warning(msg)
                self._fire_alerts(status, msg)
            elif not status.alert_active and was_alert:
                msg = f"RECOVERY [{host.name} {host.address}]: back to normal"
                logger.info(msg)
                self._fire_alerts(status, msg)

    def _poll_cycle(self) -> None:
        """Single monitoring cycle: poll all hosts in parallel."""
        threads = [
            threading.Thread(target=self._poll_host, args=(h,), daemon=True)
            for h in self._hosts
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

    def _run_loop(self) -> None:
        while self._running:
            start = time.monotonic()
            self._poll_cycle()
            elapsed = time.monotonic() - start
            sleep_time = max(0, self._config.interval_seconds - elapsed)
            time.sleep(sleep_time)

    def start(self) -> None:
        self._running = True
        t = threading.Thread(target=self._run_loop, daemon=True, name="monitor-loop")
        t.start()
        self._threads.append(t)
        logger.info("Monitor started — %d hosts, interval=%ds",
                    len(self._hosts), self._config.interval_seconds)

    def stop(self) -> None:
        self._running = False
        logger.info("Monitor stopped")

    def snapshot(self) -> list[HostStatus]:
        """Return a sorted copy of all host statuses (no lock held by caller)."""
        with self._lock:
            statuses = list(self._statuses.values())
        statuses.sort(key=lambda s: (s.status_label != "DOWN", s.config.group))
        return statuses
