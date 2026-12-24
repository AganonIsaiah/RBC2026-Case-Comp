"""SQLite cache for paid API responses.

Reruns are free, but every entry keeps the latency and cost of the original call, so
benchmarks report what a cold run would have cost.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def content_hash(*parts: Any) -> str:
    blob = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CachedResponse:
    value: dict[str, Any]
    latency_ms: float
    cost_usd: float
    created_at: float


class ResponseCache:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS responses (namespace TEXT, key TEXT, value TEXT, "
            "latency_ms REAL, cost_usd REAL, created_at REAL, PRIMARY KEY (namespace, key))"
        )
        self._conn.commit()

    def get(self, namespace: str, key: str) -> CachedResponse | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT value, latency_ms, cost_usd, created_at FROM responses "
                "WHERE namespace=? AND key=?",
                (namespace, key),
            ).fetchone()
        if row is None:
            return None
        return CachedResponse(json.loads(row[0]), row[1], row[2], row[3])

    def put(
        self, namespace: str, key: str, value: dict[str, Any], latency_ms: float, cost_usd: float
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO responses VALUES (?, ?, ?, ?, ?, ?)",
                (
                    namespace,
                    key,
                    json.dumps(value, ensure_ascii=False),
                    latency_ms,
                    cost_usd,
                    time.time(),
                ),
            )
            self._conn.commit()

    def count(self, namespace: str | None = None) -> int:
        with self._lock:
            if namespace:
                return self._conn.execute(
                    "SELECT COUNT(*) FROM responses WHERE namespace=?", (namespace,)
                ).fetchone()[0]
            return self._conn.execute("SELECT COUNT(*) FROM responses").fetchone()[0]
