"""SQLite storage for runs, evaluations and human decisions."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, created_at REAL, suite TEXT, languages TEXT, status TEXT,
    total INTEGER, done INTEGER, error TEXT, finished_at REAL, mock INTEGER
);
CREATE TABLE IF NOT EXISTS evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, created_at REAL, language TEXT,
    source_id TEXT, recommendation TEXT, route TEXT, error_type TEXT,
    status TEXT DEFAULT 'pending', payload TEXT
);
CREATE INDEX IF NOT EXISTS idx_eval_run ON evaluations(run_id);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, evaluation_id INTEGER, decision TEXT, reason TEXT,
    corrected_text TEXT, reviewer TEXT, created_at REAL
);
"""


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, args)
            self._conn.commit()
            return cur

    def _all(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, args).fetchall()

    # -- runs
    def create_run(self, suite: str, languages: list[str], total: int, mock: bool) -> str:
        rid = uuid.uuid4().hex[:12]
        self._exec(
            "INSERT INTO runs VALUES (?, ?, ?, ?, 'running', ?, 0, NULL, NULL, ?)",
            (rid, time.time(), suite, json.dumps(languages), total, int(mock)),
        )
        return rid

    def advance_run(self, rid: str) -> None:
        self._exec("UPDATE runs SET done = done + 1 WHERE id=?", (rid,))

    def finish_run(self, rid: str, error: str | None = None) -> None:
        self._exec(
            "UPDATE runs SET status=?, error=?, finished_at=? WHERE id=?",
            ("failed" if error else "finished", error, time.time(), rid),
        )

    def get_run(self, rid: str) -> dict[str, Any] | None:
        rows = self._all("SELECT * FROM runs WHERE id=?", (rid,))
        if not rows:
            return None
        run = dict(rows[0])
        run["languages"] = json.loads(run["languages"])
        run["mock"] = bool(run["mock"])
        counts = {"pass": 0, "fail": 0, "unresolved": 0}
        for r in self._all(
            "SELECT recommendation, COUNT(*) n FROM evaluations WHERE run_id=? GROUP BY recommendation",
            (rid,),
        ):
            counts[r["recommendation"]] = r["n"]
        run["counts"] = counts
        run["by_language"] = {
            lang: {"pass": 0, "fail": 0, "unresolved": 0} for lang in run["languages"]
        }
        for r in self._all(
            "SELECT language, recommendation, COUNT(*) n FROM evaluations WHERE run_id=? GROUP BY language, recommendation",
            (rid,),
        ):
            run["by_language"].setdefault(r["language"], {"pass": 0, "fail": 0, "unresolved": 0})[
                r["recommendation"]
            ] = r["n"]
        return run

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        ids = [
            r["id"]
            for r in self._all("SELECT id FROM runs ORDER BY created_at DESC LIMIT ?", (limit,))
        ]
        return [r for i in ids if (r := self.get_run(i))]

    # -- evaluations
    def add_evaluation(
        self, run_id: str | None, source_id: str | None, result: dict[str, Any]
    ) -> int:
        cur = self._exec(
            "INSERT INTO evaluations (run_id, created_at, language, source_id, recommendation, route, "
            "error_type, payload) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id, time.time(), result["input"]["language"], source_id, result["recommendation"],
                result["route"], result["error_type"],
                json.dumps(result, ensure_ascii=False),
            ),
        )  # fmt: skip
        return int(cur.lastrowid)

    def list_evaluations(
        self,
        language: str | None = None,
        status: str | None = None,
        error_type: str | None = None,
        run_id: str | None = None,
        recommendation: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        where, args = [], []
        for col, val in (("language", language), ("status", status), ("error_type", error_type),
                         ("run_id", run_id), ("recommendation", recommendation)):  # fmt: skip
            if val:
                where.append(f"{col}=?")
                args.append(val)
        sql = "SELECT id, run_id, created_at, language, source_id, recommendation, route, error_type, status, payload FROM evaluations"
        if where:
            sql += " WHERE " + " AND ".join(where)
        # Unresolved and failing items first: they need attention.
        sql += " ORDER BY CASE recommendation WHEN 'unresolved' THEN 0 WHEN 'fail' THEN 1 ELSE 2 END, id DESC LIMIT ?"
        out = []
        for r in self._all(sql, (*args, limit)):
            d = dict(r)
            payload = json.loads(d.pop("payload"))
            d["reply_preview"] = payload["input"]["reply"][:140]
            d["mock"] = payload.get("mock", False)
            out.append(d)
        return out

    def get_evaluation(self, eid: int) -> dict[str, Any] | None:
        rows = self._all("SELECT * FROM evaluations WHERE id=?", (eid,))
        if not rows:
            return None
        d = dict(rows[0])
        d["result"] = json.loads(d.pop("payload"))
        d["decisions"] = [
            dict(x)
            for x in self._all("SELECT * FROM decisions WHERE evaluation_id=? ORDER BY id", (eid,))
        ]
        return d

    def add_decision(
        self, eid: int, decision: str, reason: str, corrected: str | None, reviewer: str | None
    ) -> dict[str, Any]:
        self._exec(
            "INSERT INTO decisions (evaluation_id, decision, reason, corrected_text, reviewer, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (eid, decision, reason, corrected, reviewer, time.time()),
        )
        self._exec(
            "UPDATE evaluations SET status=? WHERE id=?",
            ("approved" if decision == "approve" else "rejected", eid),
        )
        return self.get_evaluation(eid)  # type: ignore[return-value]

    def export_decisions(self, path: Path) -> int:
        """Every decision with its input, as JSONL. Export only: nothing is retrained."""
        rows = self._all(
            "SELECT d.*, e.payload FROM decisions d JOIN evaluations e ON e.id = d.evaluation_id ORDER BY d.id"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            for r in rows:
                payload = json.loads(r["payload"])
                f.write(json.dumps({
                    "evaluation_id": r["evaluation_id"], "decision": r["decision"], "reason": r["reason"],
                    "corrected_text": r["corrected_text"], "reviewer": r["reviewer"], "decided_at": r["created_at"],
                    "input": payload["input"], "bot_recommendation": payload["recommendation"],
                    "label": "clean" if r["decision"] == "approve" else "error",
                }, ensure_ascii=False) + "\n")  # fmt: skip
        return len(rows)
