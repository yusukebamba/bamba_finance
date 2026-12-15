"""SQLite に状態を保存する（正本）。スプレッドシートはここからの書き出し。"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .engine import Position

SCHEMA = """
CREATE TABLE IF NOT EXISTS candidates (
  date TEXT, code TEXT, name TEXT, price REAL, change REAL, close_limit INTEGER,
  material TEXT, category TEXT, dilution INTEGER, tob INTEGER, reason TEXT,
  selected INTEGER, skip_reason TEXT,
  status TEXT,             -- pending / entered / unfilled / skipped / nodata
  PRIMARY KEY (date, code)
);
CREATE TABLE IF NOT EXISTS positions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT, open INTEGER
);
CREATE TABLE IF NOT EXISTS runs (date TEXT PRIMARY KEY, note TEXT);
CREATE TABLE IF NOT EXISTS confirm (     -- 確認型: 翌日終値がS高終値を上回ったら、その次の日に買う
  date TEXT, code TEXT, status TEXT, armed_day TEXT, PRIMARY KEY (date, code)
);
"""


class Store:
    def __init__(self, path: str = "data/sim.db"):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # --- candidates
    def add_candidate(self, c: dict) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO candidates VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (c["date"], c["code"], c["name"], c.get("price"), c.get("change"), int(c["close_limit"]),
             c["material"], c["category"], int(c["dilution"]), int(c["tob"]), c["reason"],
             int(c["selected"]), c["skip_reason"], c["status"]))
        self.db.commit()

    def pending(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM candidates WHERE status='pending'")]

    def set_status(self, date: str, code: str, status: str) -> None:
        self.db.execute("UPDATE candidates SET status=? WHERE date=? AND code=?", (status, date, code))
        self.db.commit()

    def candidates(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM candidates ORDER BY date, code")]

    # --- confirm（確認型エントリー）
    def unchecked_for_confirm(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT c.* FROM candidates c LEFT JOIN confirm f ON c.date=f.date AND c.code=f.code "
            "WHERE c.selected=1 AND f.date IS NULL")]

    def set_confirm(self, date: str, code: str, status: str, armed_day: str | None = None) -> None:
        self.db.execute("INSERT OR REPLACE INTO confirm VALUES (?,?,?,?)", (date, code, status, armed_day))
        self.db.commit()

    def armed(self) -> list[dict]:
        return [dict(r) | {"armed_day": r["armed_day"]} for r in self.db.execute(
            "SELECT c.*, f.armed_day FROM candidates c JOIN confirm f ON c.date=f.date AND c.code=f.code "
            "WHERE f.status='armed'")]

    # --- positions
    def add_position(self, p: Position) -> None:
        self.db.execute("INSERT INTO positions (data, open) VALUES (?, 1)", (json.dumps(p.to_dict()),))
        self.db.commit()

    def open_positions(self) -> list[tuple[int, Position]]:
        out = []
        for r in self.db.execute("SELECT id, data FROM positions WHERE open=1"):
            d = json.loads(r["data"]); d.pop("pnl", None)
            out.append((r["id"], Position(**d)))
        return out

    def save_position(self, pid: int, p: Position) -> None:
        self.db.execute("UPDATE positions SET data=?, open=? WHERE id=?",
                        (json.dumps(p.to_dict()), int(p.is_open), pid))
        self.db.commit()

    def all_positions(self) -> list[dict]:
        return [json.loads(r["data"]) for r in self.db.execute("SELECT data FROM positions ORDER BY id")]

    # --- runs
    def mark_run(self, date: str, note: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO runs VALUES (?,?)", (date, note))
        self.db.commit()

    def has_run(self, date: str) -> bool:
        return self.db.execute("SELECT 1 FROM runs WHERE date=?", (date,)).fetchone() is not None
