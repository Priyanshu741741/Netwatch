"""
Live terminal dashboard built with Rich.
Refreshes every second, shows per-host status, RTT sparklines, and alerts.
"""
import time
import threading
from datetime import datetime

from rich.console import Console
from rich.table import Table
from rich.live import Live
from rich.panel import Panel
from rich.layout import Layout
from rich.text import Text
from rich import box

from monitor import NetworkMonitor, HostStatus

console = Console()

STATUS_COLORS = {
    "UP": "bold green",
    "DOWN": "bold red",
    "DEGRADED": "bold yellow",
    "UNKNOWN": "dim white",
}

SPARKLINE_CHARS = " ▁▂▃▄▅▆▇█"


def _sparkline(values: list[float], max_val: float = None) -> str:
    """Convert a list of RTT floats into a Unicode sparkline string."""
    if not values:
        return " " * 10
    cap = max_val or max(values) or 1
    result = ""
    for v in values[-20:]:
        idx = min(int((v / cap) * (len(SPARKLINE_CHARS) - 1)), len(SPARKLINE_CHARS) - 1)
        result += SPARKLINE_CHARS[idx]
    return result.ljust(20)


def _build_host_table(statuses: list[HostStatus]) -> Table:
    table = Table(
        box=box.ROUNDED,
        show_header=True,
        header_style="bold cyan",
        border_style="grey50",
        expand=True,
    )
    table.add_column("Status", width=10)
    table.add_column("Host", min_width=24)
    table.add_column("Address", width=16)
    table.add_column("Group", width=8)
    table.add_column("RTT (ms)", width=10, justify="right")
    table.add_column("Loss %", width=8, justify="right")
    table.add_column("Uptime %", width=9, justify="right")
    table.add_column("RTT Trend (20s)", min_width=22)

    for s in statuses:
        color = STATUS_COLORS.get(s.status_label, "white")
        rtt_history = [r.rtt_avg for r in s.history]

        table.add_row(
            Text(f"● {s.status_label}", style=color),
            s.config.name,
            s.config.address,
            s.config.group,
            f"{s.last_result.rtt_avg:.1f}" if s.last_result and s.last_result.rtt_avg else "—",
            f"{s.current_loss_pct:.0f}%",
            f"{s.uptime_pct:.1f}%",
            Text(_sparkline(rtt_history), style="cyan"),
        )

    return table


def _build_summary_panel(statuses: list[HostStatus]) -> Panel:
    total = len(statuses)
    up = sum(1 for s in statuses if s.status_label == "UP")
    down = sum(1 for s in statuses if s.status_label == "DOWN")
    degraded = sum(1 for s in statuses if s.status_label == "DEGRADED")
    avg_rtts = [s.avg_rtt for s in statuses if s.avg_rtt > 0]
    fleet_rtt = sum(avg_rtts) / len(avg_rtts) if avg_rtts else 0

    now = datetime.now().strftime("%H:%M:%S")
    text = Text()
    text.append(f"[{now}]  ", style="dim")
    text.append(f"Hosts: {total}  ", style="white")
    text.append(f"UP: {up}  ", style="green")
    text.append(f"DOWN: {down}  ", style="red")
    text.append(f"DEGRADED: {degraded}  ", style="yellow")
    text.append(f"Fleet avg RTT: {fleet_rtt:.1f}ms", style="cyan")

    return Panel(text, title="Netwatch", border_style="blue")


def run_dashboard(config_path: str, refresh_interval: float = 1.0) -> None:
    monitor = NetworkMonitor(config_path)

    alert_log: list[str] = []

    def on_alert(status: HostStatus, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        alert_log.append(f"[{ts}] {message}")
        if len(alert_log) > 8:
            alert_log.pop(0)

    monitor.register_alert_callback(on_alert)
    monitor.start()

    # Allow first poll to complete
    time.sleep(3)

    def build_layout() -> Layout:
        statuses = monitor.snapshot()
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="main"),
            Layout(name="alerts", size=min(len(alert_log) + 2, 10)),
        )
        layout["header"].update(_build_summary_panel(statuses))
        layout["main"].update(_build_host_table(statuses))

        if alert_log:
            alert_text = "\n".join(alert_log[-8:])
            layout["alerts"].update(
                Panel(alert_text, title="Recent Alerts", border_style="red", style="red")
            )
        else:
            layout["alerts"].update(
                Panel("No active alerts", title="Recent Alerts", border_style="green", style="dim green")
            )
        return layout

    try:
        with Live(build_layout(), refresh_per_second=1, screen=True) as live:
            while True:
                time.sleep(refresh_interval)
                live.update(build_layout())
    except KeyboardInterrupt:
        monitor.stop()
        console.print("\n[bold cyan]Dashboard stopped.[/bold cyan]")
