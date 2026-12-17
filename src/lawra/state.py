"""Expiring per-chat conversation state. Use a separate namespace per bot."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from contextlib import closing
from typing import Protocol


class Store(Protocol):
    async def get(self, key: str) -> str | None: ...
    async def put(self, key: str, value: str, ttl: int) -> None: ...
    async def delete(self, key: str) -> None: ...


class MemoryStore:
    def __init__(self) -> None:
        self._rows: dict[str, tuple[str, float]] = {}

    async def get(self, key: str) -> str | None:
        row = self._rows.get(key)
        if row and row[1] > time.monotonic():
            return row[0]
        self._rows.pop(key, None)
        return None

    async def put(self, key: str, value: str, ttl: int) -> None:
        now = time.monotonic()
        if len(self._rows) >= 10000 and key not in self._rows:
            self._rows = {k: v for k, v in self._rows.items() if v[1] > now}
            if len(self._rows) >= 10000:
                raise RuntimeError("Use persistent storage for more active conversations")
        self._rows[key] = (value, now + ttl)

    async def delete(self, key: str) -> None:
        self._rows.pop(key, None)


class SQLiteStore:
    def __init__(self, path: str) -> None:
        if not path or path == ":memory:":
            raise ValueError("Use a database file or MemoryStore")
        self.path = path
        self._execute(
            "CREATE TABLE IF NOT EXISTS lawra_state (key TEXT PRIMARY KEY, value TEXT NOT NULL, expiry REAL NOT NULL)"
        )
        self._execute("CREATE INDEX IF NOT EXISTS lawra_expiry ON lawra_state(expiry)")

    def _execute(self, sql: str, *args: object) -> str | None:
        with closing(sqlite3.connect(self.path)) as db, db:
            if sql.startswith("INSERT"):
                db.execute("DELETE FROM lawra_state WHERE expiry<=?", (time.time(),))
            row = db.execute(sql, args).fetchone()
            return str(row[0]) if row else None

    async def get(self, key: str) -> str | None:
        return await asyncio.to_thread(
            self._execute,
            "SELECT value FROM lawra_state WHERE key=? AND expiry>?",
            key,
            time.time(),
        )

    async def put(self, key: str, value: str, ttl: int) -> None:
        await asyncio.to_thread(
            self._execute,
            "INSERT OR REPLACE INTO lawra_state VALUES(?,?,?)",
            key,
            value,
            time.time() + ttl,
        )

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._execute, "DELETE FROM lawra_state WHERE key=?", key)


class RedisClient(Protocol):
    async def get(self, key: str) -> str | bytes | None: ...
    async def set(self, key: str, value: str, *, ex: int) -> object: ...
    async def delete(self, key: str) -> object: ...


class RedisStore:
    def __init__(self, client: RedisClient) -> None:
        self.client = client

    async def get(self, key: str) -> str | None:
        value = await self.client.get(key)
        return value.decode() if isinstance(value, bytes) else value

    async def put(self, key: str, value: str, ttl: int) -> None:
        await self.client.set(key, value, ex=ttl)

    async def delete(self, key: str) -> None:
        await self.client.delete(key)


class Conversation:
    def __init__(self, store: Store, key: str) -> None:
        self._store = store
        self._key = key
        self.step = ""
        self.data: dict[str, str] = {}

    async def load(self) -> None:
        value = await self._store.get(self._key)
        if value:
            self.step, self.data = json.loads(value)

    async def set(self, step: str, *, ttl: int = 900, **data: str) -> None:
        if not step or not 1 <= ttl <= 86400:
            raise ValueError("Supply a step and TTL of 1 to 86400 seconds")
        payload = json.dumps([step, data], ensure_ascii=False)
        if len(payload.encode()) > 16384:
            raise ValueError("State exceeds 16 KiB")
        await self._store.put(self._key, payload, ttl)
        self.step, self.data = step, data

    async def clear(self) -> None:
        await self._store.delete(self._key)
        self.step, self.data = "", {}
