from __future__ import annotations

import hashlib
import os
import socket
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote, unquote

import pytest

import app.database.db as db_module
from app.config import settings

PRODUCTION_DB_PATH = Path(settings.database_path).resolve()

_REAL_SQLITE_CONNECT = sqlite3.connect
_REAL_SOCKET_CONNECT = socket.socket.connect
_REAL_SOCKET_CONNECT_EX = socket.socket.connect_ex
_REAL_GETADDRINFO = socket.getaddrinfo
_BLOCKED_NETWORK_CONNECTIONS: list[str] = []
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _sqlite_readonly_uri(db_path: Path) -> str:
    return "file:" + quote(Path(db_path).resolve().as_posix(), safe="/:") + "?mode=ro"


def _database_target_path(database: object) -> Path | None:
    if isinstance(database, bytes):
        text = os.fsdecode(database)
    elif isinstance(database, (str, os.PathLike)):
        raw = os.fspath(database)
        text = os.fsdecode(raw) if isinstance(raw, bytes) else raw
    else:
        return None
    if not text or text == ":memory:" or text.startswith("file::memory:"):
        return None
    if text.startswith("file:"):
        body = unquote(text[5:].split("?", 1)[0])
        if body.startswith("//"):
            body = body.lstrip("/")
        text = body
    if not text:
        return None
    try:
        return Path(text).expanduser().resolve()
    except OSError:
        return None


def _guarded_sqlite_connect(
    database,
    timeout=5.0,
    detect_types=0,
    isolation_level="",
    check_same_thread=True,
    factory=sqlite3.Connection,
    cached_statements=128,
    uri=False,
    **kwargs,
):
    if _database_target_path(database) == PRODUCTION_DB_PATH:
        conn = _REAL_SQLITE_CONNECT(
            _sqlite_readonly_uri(PRODUCTION_DB_PATH),
            timeout=timeout,
            detect_types=detect_types,
            isolation_level=isolation_level,
            check_same_thread=check_same_thread,
            factory=factory,
            cached_statements=cached_statements,
            uri=True,
            **kwargs,
        )
        conn.execute("PRAGMA query_only = ON")
        return conn
    return _REAL_SQLITE_CONNECT(
        database,
        timeout=timeout,
        detect_types=detect_types,
        isolation_level=isolation_level,
        check_same_thread=check_same_thread,
        factory=factory,
        cached_statements=cached_statements,
        uri=uri,
        **kwargs,
    )


def _blocked_network(address: object) -> str:
    message = f"默认测试禁止真实外网连接：{address!r}"
    _BLOCKED_NETWORK_CONNECTIONS.append(message)
    return message


def _address_host(address: object) -> str | None:
    if isinstance(address, tuple) and address:
        host = address[0]
        if isinstance(host, bytes):
            host = host.decode("ascii", "ignore")
        return str(host).strip("[]").lower()
    return None


def _guarded_getaddrinfo(host, port, *args, **kwargs):
    if isinstance(host, bytes):
        name = host.decode("ascii", "ignore")
    else:
        name = "" if host is None else str(host)
    normalized = name.strip("[]").lower()
    if normalized and normalized not in _LOOPBACK_HOSTS:
        raise RuntimeError(_blocked_network((host, port)))
    return _REAL_GETADDRINFO(host, port, *args, **kwargs)


def _guarded_socket_connect(self, address):
    host = _address_host(address)
    if host is not None and host not in _LOOPBACK_HOSTS:
        raise RuntimeError(_blocked_network(address))
    return _REAL_SOCKET_CONNECT(self, address)


def _guarded_socket_connect_ex(self, address):
    host = _address_host(address)
    if host is not None and host not in _LOOPBACK_HOSTS:
        raise RuntimeError(_blocked_network(address))
    return _REAL_SOCKET_CONNECT_EX(self, address)


def pytest_configure(config) -> None:
    sqlite3.connect = _guarded_sqlite_connect
    socket.getaddrinfo = _guarded_getaddrinfo
    socket.socket.connect = _guarded_socket_connect
    socket.socket.connect_ex = _guarded_socket_connect_ex


def pytest_unconfigure(config) -> None:
    sqlite3.connect = _REAL_SQLITE_CONNECT
    socket.getaddrinfo = _REAL_GETADDRINFO
    socket.socket.connect = _REAL_SOCKET_CONNECT
    socket.socket.connect_ex = _REAL_SOCKET_CONNECT_EX


def pytest_sessionstart(session) -> None:
    _BLOCKED_NETWORK_CONNECTIONS.clear()


def production_db_fingerprint(db_path: Path | str) -> dict:
    path = Path(db_path)
    if not path.exists():
        return {"exists": False}
    stat = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    conn = _REAL_SQLITE_CONNECT(_sqlite_readonly_uri(path), uri=True)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        conn.close()
    return {
        "exists": True,
        "sha256": digest.hexdigest(),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "integrity_check": integrity,
    }


def assert_production_db_unchanged(db_path: Path | str, before: dict) -> None:
    after = production_db_fingerprint(db_path)
    if after != before:
        changed = ", ".join(
            f"{key}: before={before.get(key)!r}, after={after.get(key)!r}"
            for key in sorted(set(before) | set(after))
            if before.get(key) != after.get(key)
        )
        raise AssertionError(f"测试导致数据库发生变化：{db_path}；{changed}")


@contextmanager
def readonly_production_connection():
    """只读正式库连接，供只读断言使用，不开启写事务。"""
    conn = _REAL_SQLITE_CONNECT(_sqlite_readonly_uri(PRODUCTION_DB_PATH), uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture(scope="session", autouse=True)
def production_db_guard():
    """正式库只读守卫：SHA256 内容指纹 + 大小/mtime/integrity_check。"""
    before = production_db_fingerprint(PRODUCTION_DB_PATH)
    yield
    assert_production_db_unchanged(PRODUCTION_DB_PATH, before)


@pytest.fixture(scope="session", autouse=True)
def default_network_guard():
    """默认测试禁止任何真实外网连接；即使异常被吞掉，收尾也会失败。"""
    yield
    assert not _BLOCKED_NETWORK_CONNECTIONS, (
        "默认测试尝试访问真实外网：" + "; ".join(_BLOCKED_NETWORK_CONNECTIONS[:5])
    )


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    db_path = (tmp_path / "test_market.db").resolve()
    assert db_path != PRODUCTION_DB_PATH
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db_path))
    db_module.init_db(db_path=db_path)
    return db_path


@pytest.fixture
def temp_db_copy(tmp_path, monkeypatch):
    """返回可写的正式库临时副本；任何测试写入只能落到此副本。"""
    source_path = PRODUCTION_DB_PATH
    copy_path = (tmp_path / "production_copy.db").resolve()
    assert copy_path != source_path
    source = _REAL_SQLITE_CONNECT(_sqlite_readonly_uri(source_path), uri=True)
    target = _REAL_SQLITE_CONNECT(copy_path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=copy_path))
    return copy_path


def make_pool_record(code: str = "510300", name: str = "测试ETF") -> dict:
    return {
        "code": code,
        "name": name,
        "category": "宽基指数ETF",
        "fund_type": "指数型-股票",
        "tracking_index": "测试指数",
        "established_date": "2012-05-04",
        "listing_date": "2012-05-28",
        "listing_date_source": "测试",
        "last_trade_date": "2024-01-03",
        "history_rows": 2,
        "latest_price": 1.2,
        "data_source": "test",
        "source_tested_at": "2024-01-03T15:00:00",
        "status": "active",
    }
