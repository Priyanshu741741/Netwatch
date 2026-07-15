"""
Planned maintenance window manager.
Suppresses alerts for declared windows and auto-resumes monitoring
with a pre/post health check when the window closes.
"""
import time
import json
import os
import threading
from dataclasses import dataclass, asdict
from typing import Optional, Callable


WINDOWS_FILE = os.path.join(
    os.path.dirname(__file__), "..", "..", "config", "maintenance_windows.json"
)


@dataclass
class MaintenanceWindow:
    id: str
    host: str
    reason: str
    start_ts: float
    end_ts: float
    created_by: str = "noc"
    closed: bool = False

    @property
    def is_active(self) -> bool:
        now = time.time()
        return self.start_ts <= now <= self.end_ts and not self.closed

    @property
    def is_expired(self) -> bool:
        return time.time() > self.end_ts or self.closed

    def duration_minutes(self) -> float:
        return (self.end_ts - self.start_ts) / 60


class MaintenanceManager:
    """
    Persists maintenance windows to JSON so they survive process restarts.
    Provides hooks for pre/post-window health checks.
    """

    def __init__(self, on_window_end: Optional[Callable[[MaintenanceWindow], None]] = None):
        self._windows: dict[str, MaintenanceWindow] = {}
        self._on_window_end = on_window_end
        self._lock = threading.Lock()
        self._load()
        threading.Thread(target=self._expiry_watcher, daemon=True).start()

    def _load(self) -> None:
        if os.path.exists(WINDOWS_FILE):
            with open(WINDOWS_FILE) as f:
                raw = json.load(f)
            for entry in raw:
                w = MaintenanceWindow(**entry)
                self._windows[w.id] = w

    def _save(self) -> None:
        os.makedirs(os.path.dirname(WINDOWS_FILE), exist_ok=True)
        with open(WINDOWS_FILE, "w") as f:
            json.dump([asdict(w) for w in self._windows.values()], f, indent=2)

    def open_window(
        self,
        host: str,
        reason: str,
        duration_minutes: float,
        created_by: str = "noc",
    ) -> MaintenanceWindow:
        window_id = f"{host}-{int(time.time())}"
        now = time.time()
        window = MaintenanceWindow(
            id=window_id,
            host=host,
            reason=reason,
            start_ts=now,
            end_ts=now + duration_minutes * 60,
            created_by=created_by,
        )
        with self._lock:
            self._windows[window_id] = window
            self._save()

        print(f"[MAINT] Window opened for {host}: {reason} ({duration_minutes:.0f}m)")
        return window

    def close_window(self, window_id: str) -> None:
        with self._lock:
            if window_id in self._windows:
                self._windows[window_id].closed = True
                self._save()
                print(f"[MAINT] Window {window_id} manually closed")

    def is_in_maintenance(self, host: str) -> bool:
        with self._lock:
            return any(
                w.host == host and w.is_active for w in self._windows.values()
            )

    def active_windows(self) -> list[MaintenanceWindow]:
        with self._lock:
            return [w for w in self._windows.values() if w.is_active]

    def _expiry_watcher(self) -> None:
        """Background thread that fires the end-callback when windows expire."""
        while True:
            time.sleep(30)
            with self._lock:
                for w in list(self._windows.values()):
                    if w.is_expired and not w.closed:
                        w.closed = True
                        self._save()
                        print(f"[MAINT] Window expired for {w.host}: {w.reason}")
                        if self._on_window_end:
                            threading.Thread(
                                target=self._on_window_end, args=(w,), daemon=True
                            ).start()

    def list_all(self) -> list[MaintenanceWindow]:
        with self._lock:
            return sorted(self._windows.values(), key=lambda w: w.start_ts, reverse=True)
