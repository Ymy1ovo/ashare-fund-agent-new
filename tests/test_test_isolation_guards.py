from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

import app.database.db as db_module
from tests.conftest import (
    PRODUCTION_DB_PATH, assert_production_db_unchanged,
    production_db_fingerprint,
)


def test_fingerprint_detects_content_change_with_same_size_and_mtime(tmp_path):
    db = tmp_path / "guard_probe.db"
    conn = sqlite3.connect(db)
    conn.execute("create table t (v text not null)")
    conn.execute("insert into t values ('aaaa')")
    conn.commit()
    conn.close()
    before = production_db_fingerprint(db)
    original = db.stat()

    conn = sqlite3.connect(db)
    conn.execute("update t set v='bbbb'")
    conn.commit()
    conn.close()
    os.utime(db, ns=(original.st_atime_ns, original.st_mtime_ns))

    after = production_db_fingerprint(db)
    assert after["size"] == before["size"]
    assert after["mtime_ns"] == before["mtime_ns"]
    assert after["sha256"] != before["sha256"]
    assert after["integrity_check"] == "ok"
    with pytest.raises(AssertionError, match="发生变化"):
        assert_production_db_unchanged(db, before)


def test_production_connection_is_forced_readonly_in_tests():
    conn = sqlite3.connect(PRODUCTION_DB_PATH)
    try:
        assert conn.execute("PRAGMA query_only").fetchone()[0] == 1
        row = conn.execute("PRAGMA database_list").fetchone()
        assert Path(row[2]).resolve() == PRODUCTION_DB_PATH
    finally:
        conn.close()


def test_temp_db_copy_is_writable_and_isolated_from_production(temp_db_copy):
    copy_path = Path(temp_db_copy).resolve()
    assert copy_path != PRODUCTION_DB_PATH
    before = production_db_fingerprint(PRODUCTION_DB_PATH)

    conn = sqlite3.connect(copy_path)
    try:
        conn.execute("create table if not exists _isolation_probe (x integer)")
        conn.execute("insert into _isolation_probe values (1)")
        conn.commit()
    finally:
        conn.close()

    with db_module.get_connection() as conn:
        conn.execute("insert into _isolation_probe values (2)")
    check = sqlite3.connect(copy_path)
    try:
        assert check.execute(
            "select count(*) from _isolation_probe").fetchone()[0] == 2
    finally:
        check.close()
    assert production_db_fingerprint(PRODUCTION_DB_PATH) == before
