"""SQLite persistence: conversations, messages, per-shipment timeline events, the idempotent write ledger,
the opt-out block list and LLM usage. One connection guarded by a lock is plenty for this pilot."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY, awb TEXT NOT NULL, ndr_id TEXT, brand TEXT, reason_code TEXT, city TEXT,
  customer_first TEXT, phone_hash TEXT, phone_masked TEXT, language TEXT,
  status TEXT NOT NULL, outcome TEXT, human INTEGER DEFAULT 0, needs_ops INTEGER DEFAULT 0,
  state_json TEXT, ndr_json TEXT, key_ref TEXT DEFAULT 'env',
  created_at REAL, updated_at REAL, ndr_received_at REAL, first_message_at REAL, resolved_at REAL,
  last_customer_at REAL, last_agent_at REAL, reminder_sent_at REAL
);
CREATE INDEX IF NOT EXISTS idx_conv_awb ON conversations(awb);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL,
  ts REAL NOT NULL, meta_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conv_id);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id TEXT, awb TEXT, ts REAL NOT NULL, type TEXT NOT NULL, detail_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_evt_awb ON events(awb);
CREATE TABLE IF NOT EXISTS writes (
  idem_key TEXT PRIMARY KEY, conv_id TEXT, awb TEXT, action TEXT, payload_json TEXT,
  status TEXT, response_json TEXT, attempts INTEGER DEFAULT 0, created_at REAL, updated_at REAL
);
CREATE TABLE IF NOT EXISTS optouts (phone_hash TEXT PRIMARY KEY, awb TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS ndr_seen (ndr_id TEXT PRIMARY KEY, ts REAL);
CREATE TABLE IF NOT EXISTS llm_usage (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id TEXT, ts REAL, tokens_in INTEGER, tokens_out INTEGER, cost_inr REAL
);
"""


def new_id(prefix: str = "c") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class Store:
    def __init__(self, path: str = ":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.db.executescript(SCHEMA)
            self.db.commit()

    # ---- helpers ------------------------------------------------------------------------------
    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur

    def _all(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def _one(self, sql: str, args: tuple = ()) -> dict | None:
        with self.lock:
            r = self.db.execute(sql, args).fetchone()
            return dict(r) if r else None

    # ---- conversations ------------------------------------------------------------------------
    def create_conversation(self, **f: Any) -> str:
        cid = f.pop("id", None) or new_id("c")
        now = time.time()
        f.setdefault("created_at", now)
        f.setdefault("updated_at", now)
        f["state_json"] = json.dumps(f.pop("state", {}))
        f["ndr_json"] = json.dumps(f.pop("ndr", {}))
        cols = ["id"] + list(f)
        self._exec(f"INSERT INTO conversations ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                   (cid, *f.values()))
        return cid

    def get_conversation(self, cid: str) -> dict | None:
        r = self._one("SELECT * FROM conversations WHERE id=?", (cid,))
        if r:
            r["state"] = json.loads(r.pop("state_json") or "{}")
            r["ndr"] = json.loads(r.pop("ndr_json") or "{}")
        return r

    def update_conversation(self, cid: str, **f: Any) -> None:
        if "state" in f:
            f["state_json"] = json.dumps(f.pop("state"))
        f["updated_at"] = time.time()
        sets = ",".join(f"{k}=?" for k in f)
        self._exec(f"UPDATE conversations SET {sets} WHERE id=?", (*f.values(), cid))

    def latest_for_awb(self, awb: str) -> dict | None:
        r = self._one("SELECT id FROM conversations WHERE awb=? ORDER BY created_at DESC LIMIT 1", (awb,))
        return self.get_conversation(r["id"]) if r else None

    def list_conversations(self, status: str | None = None, reason: str | None = None, brand: str | None = None,
                           language: str | None = None, q: str | None = None, needs_ops: bool | None = None,
                           limit: int = 200) -> list[dict]:
        where, args = [], []
        for col, val in (("status", status), ("reason_code", reason), ("brand", brand), ("language", language)):
            if val:
                where.append(f"{col}=?")
                args.append(val)
        if needs_ops is not None:
            where.append("needs_ops=?")
            args.append(1 if needs_ops else 0)
        if q:
            where.append("(awb LIKE ? OR customer_first LIKE ? OR id LIKE ?)")
            args += [f"%{q}%"] * 3
        sql = ("SELECT id,awb,ndr_id,brand,reason_code,city,customer_first,phone_masked,language,status,outcome,human,"
               "needs_ops,created_at,updated_at,resolved_at,last_customer_at,last_agent_at FROM conversations")
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        return self._all(sql, (*args, limit))

    def active_for_reminders(self) -> list[dict]:
        rows = self._all("SELECT id FROM conversations WHERE status IN ('open') AND human=0")
        return [self.get_conversation(r["id"]) for r in rows]

    # ---- messages & events --------------------------------------------------------------------
    def add_message(self, cid: str, role: str, text: str, meta: dict | None = None) -> int:
        cur = self._exec("INSERT INTO messages (conv_id,role,text,ts,meta_json) VALUES (?,?,?,?,?)",
                         (cid, role, text, time.time(), json.dumps(meta or {})))
        return cur.lastrowid

    def messages(self, cid: str) -> list[dict]:
        return self._all("SELECT id,role,text,ts FROM messages WHERE conv_id=? ORDER BY id", (cid,))

    def add_event(self, cid: str | None, awb: str, type_: str, detail: dict | None = None) -> None:
        self._exec("INSERT INTO events (conv_id,awb,ts,type,detail_json) VALUES (?,?,?,?,?)",
                   (cid, awb, time.time(), type_, json.dumps(detail or {}, ensure_ascii=False)))

    def timeline(self, awb: str) -> list[dict]:
        rows = self._all("SELECT conv_id,ts,type,detail_json FROM events WHERE awb=? ORDER BY id", (awb,))
        for r in rows:
            r["detail"] = json.loads(r.pop("detail_json") or "{}")
        return rows

    # ---- write ledger -------------------------------------------------------------------------
    def get_write(self, key: str) -> dict | None:
        return self._one("SELECT * FROM writes WHERE idem_key=?", (key,))

    def upsert_write(self, key: str, **f: Any) -> None:
        now = time.time()
        if self.get_write(key) is None:
            self._exec("INSERT INTO writes (idem_key,conv_id,awb,action,payload_json,status,attempts,created_at,updated_at)"
                       " VALUES (?,?,?,?,?,?,?,?,?)",
                       (key, f.get("conv_id"), f.get("awb"), f.get("action"), json.dumps(f.get("payload", {})),
                        f.get("status", "pending"), 0, now, now))
        sets = {k: v for k, v in f.items() if k in ("status", "response_json", "attempts")}
        if sets:
            self._exec("UPDATE writes SET " + ",".join(f"{k}=?" for k in sets) + ",updated_at=? WHERE idem_key=?",
                       (*sets.values(), now, key))

    def unresolved_writes(self) -> list[dict]:
        return self._all("SELECT * FROM writes WHERE status IN ('unknown','pending')")

    # ---- opt-outs, seen NDRs, LLM usage -------------------------------------------------------
    def add_optout(self, phone_hash: str, awb: str) -> None:
        self._exec("INSERT OR IGNORE INTO optouts (phone_hash,awb,ts) VALUES (?,?,?)", (phone_hash, awb, time.time()))

    def is_opted_out(self, phone_hash: str) -> bool:
        return bool(phone_hash) and self._one("SELECT 1 AS x FROM optouts WHERE phone_hash=?", (phone_hash,)) is not None

    def mark_ndr_seen(self, ndr_id: str) -> bool:
        """True if newly marked, False if we had already seen it."""
        with self.lock:
            cur = self.db.execute("INSERT OR IGNORE INTO ndr_seen (ndr_id,ts) VALUES (?,?)", (ndr_id, time.time()))
            self.db.commit()
            return cur.rowcount == 1

    def add_llm_usage(self, cid: str | None, tin: int, tout: int, cost: float) -> None:
        self._exec("INSERT INTO llm_usage (conv_id,ts,tokens_in,tokens_out,cost_inr) VALUES (?,?,?,?,?)",
                   (cid, time.time(), tin, tout, cost))

    # ---- metrics ------------------------------------------------------------------------------
    def metrics_raw(self) -> dict:
        convs = self._all("SELECT status,outcome,reason_code,brand,language,created_at,resolved_at,ndr_received_at,"
                          "first_message_at,needs_ops,human FROM conversations")
        msgs = self._one("SELECT COUNT(*) AS n FROM messages WHERE role='agent'")["n"]
        llm = self._one("SELECT COALESCE(SUM(cost_inr),0) AS c, COUNT(*) AS n FROM llm_usage")
        return {"conversations": convs, "agent_messages": msgs, "llm_cost": llm["c"], "llm_calls": llm["n"]}
