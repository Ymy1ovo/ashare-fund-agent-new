"""阶段 3B-9.21：组合表迁移原子性/幂等/失败恢复演练专项测试。

全部使用 tmp_path 临时 SQLite，不连接/不写正式数据库。
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.portfolio.migration as PM  # noqa: E402
import app.portfolio.migration_cli as M  # noqa: E402


def _base_db(tmp_path: Path, name: str = "base.db") -> Path:
    db = tmp_path / name
    con = sqlite3.connect(db)
    try:
        con.execute("CREATE TABLE fund_seed (id INTEGER PRIMARY KEY, code TEXT, note TEXT)")
        con.execute("INSERT INTO fund_seed VALUES (1, '100001', '保留数据')")
        con.commit()
    finally:
        con.close()
    return db


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tables(path: Path) -> set[str]:
    con = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        return {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        con.close()


def _seed_rows(path: Path):
    con = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        return con.execute("SELECT * FROM fund_seed ORDER BY id").fetchall()
    finally:
        con.close()


def _run(capsys, args):
    code = M.main(args)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_ensure_portfolio_schema_is_atomic_on_mid_sql_failure(tmp_path, monkeypatch):
    db = _base_db(tmp_path)
    before_sha, before_rows = _sha(db), _seed_rows(db)
    original = PM.read_migration_sql
    broken_sql = (
        "CREATE TABLE portfolio_atomic_probe (id INTEGER);\n"
        "CREATE TABLE portfolio_atomic_probe2 (id INTEGER);\n"
        "THIS IS NOT VALID SQL;\n"
    )
    monkeypatch.setattr(PM, "read_migration_sql", lambda: broken_sql)
    with pytest.raises(sqlite3.Error):
        PM.ensure_portfolio_schema(db)
    # 失败后不得留下任何半成品表；原数据与文件字节不变。
    tables = _tables(db)
    assert "portfolio_atomic_probe" not in tables
    assert "portfolio_atomic_probe2" not in tables
    assert not ({"portfolio", "portfolio_holding",
                 "portfolio_snapshot", "portfolio_snapshot_holding"} & tables)
    assert _sha(db) == before_sha
    assert _seed_rows(db) == before_rows
    # 恢复正确 SQL 后可正常迁移，证明连接/数据库未被破坏。
    monkeypatch.setattr(PM, "read_migration_sql", original)
    result = PM.ensure_portfolio_schema(db)
    assert result["changed"] is True
    assert _tables(db) >= {"portfolio", "portfolio_holding",
                           "portfolio_snapshot", "portfolio_snapshot_holding"}


def test_ensure_portfolio_schema_idempotent_reports_changed(tmp_path):
    db = _base_db(tmp_path)
    r1 = PM.ensure_portfolio_schema(db)
    assert r1["changed"] is True
    assert r1["already_initialized"] is False
    con = sqlite3.connect(db)
    try:
        con.execute("INSERT INTO portfolio (portfolio_name, currency, created_at, updated_at) "
                    "VALUES ('幂等测试', 'CNY', 't', 't')")
        con.commit()
    finally:
        con.close()
    tables1 = _tables(db)
    sha1 = _sha(db)
    r2 = PM.ensure_portfolio_schema(db)
    assert r2["changed"] is False
    assert r2["already_initialized"] is True
    assert r2["tables"]["portfolio"] == 1
    assert _tables(db) == tables1
    assert _sha(db) == sha1
    assert r2["tables"]["portfolio_holding"] == 0


def test_cli_apply_failure_restores_backup_and_target_is_unchanged(tmp_path, monkeypatch, capsys):
    db = _base_db(tmp_path, "work.db")
    before_sha, before_rows = _sha(db), _seed_rows(db)
    backup_dir = tmp_path / "backups"
    monkeypatch.setattr(PM, "read_migration_sql",
                        lambda: "CREATE TABLE portfolio_cli_probe (id INTEGER);\nBAD SQL;\n")
    code, out, err = _run(capsys, ["--apply", "--db", str(db),
                                   "--backup-dir", str(backup_dir)])
    assert code != 0
    doc = json.loads(out)
    assert "error" in doc
    # 目标数据库保持原样（无半成品组合表），备份存在且可读
    assert _sha(db) == before_sha
    assert _seed_rows(db) == before_rows
    assert not ({"portfolio", "portfolio_cli_probe",
                 "portfolio_holding"} & _tables(db))
    backups = list(backup_dir.glob("work.db.portfolio_backup_*"))
    assert len(backups) == 1
    assert M.verify_backup_file(backups[0])["ok"] is True
    # 备份可真实恢复：复制备份到恢复副本后字节一致、完整性 ok、seed 数据一致
    restore = tmp_path / "restored.db"
    restore.write_bytes(backups[0].read_bytes())
    assert _sha(restore) == before_sha
    con = sqlite3.connect(f"file:{restore.resolve().as_posix()}?mode=ro", uri=True)
    try:
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert con.execute("SELECT * FROM fund_seed ORDER BY id").fetchall() == before_rows
    finally:
        con.close()
    assert not ({"portfolio", "portfolio_holding"} & _tables(restore))


def test_cli_apply_success_then_second_apply_idempotent(tmp_path, capsys):
    db = _base_db(tmp_path, "work.db")
    before_sha, before_rows = _sha(db), _seed_rows(db)
    backup_dir = tmp_path / "backups"
    code1, out1, _ = _run(capsys, ["--apply", "--db", str(db),
                                   "--backup-dir", str(backup_dir)])
    assert code1 == 0, out1
    doc1 = json.loads(out1)
    assert doc1["changed"] is True
    assert doc1["backup_verified"] is True
    backup1 = Path(doc1["backup"])
    assert _sha(backup1) == before_sha
    assert _tables(db) >= {"portfolio", "portfolio_holding",
                           "portfolio_snapshot", "portfolio_snapshot_holding"}
    assert _seed_rows(db) == before_rows
    sha_after_first = _sha(db)
    code2, out2, _ = _run(capsys, ["--apply", "--db", str(db),
                                   "--backup-dir", str(backup_dir)])
    assert code2 == 0, out2
    doc2 = json.loads(out2)
    assert doc2["changed"] is False
    assert _sha(db) == sha_after_first
    assert len(list(backup_dir.glob("work.db.portfolio_backup_*"))) == 2


def test_cli_check_after_migration_readonly(tmp_path, capsys):
    db = _base_db(tmp_path, "work.db")
    assert M.main(["--apply", "--db", str(db)]) == 0
    capsys.readouterr()
    before = _sha(db)
    code, out, _ = _run(capsys, ["--check", "--db", str(db)])
    assert code == 0
    doc = json.loads(out)
    assert doc["initialized"] is True
    assert _sha(db) == before


def test_migration_sql_foreign_keys_and_checks_on_temp_db(tmp_path):
    db = _base_db(tmp_path)
    PM.ensure_portfolio_schema(db)
    con = sqlite3.connect(db)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        con.execute("INSERT INTO portfolio (portfolio_id, portfolio_name, currency, "
                    "created_at, updated_at) VALUES (1, '约束测试', 'CNY', 't', 't')")
        con.execute("INSERT INTO portfolio_holding (portfolio_id, fund_code, fund_name, "
                    "market_value, recorded_at) VALUES (1, '100001', '测试', 100.0, 't')")
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("INSERT INTO portfolio_holding (portfolio_id, fund_code, fund_name, "
                        "market_value, recorded_at) VALUES (1, 'BAD', '坏代码', 100.0, 't')")
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("INSERT INTO portfolio_holding (portfolio_id, fund_code, fund_name, "
                        "market_value, recorded_at) VALUES (1, '100001', '负市值', -1.0, 't')")
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("INSERT INTO portfolio_holding (portfolio_id, fund_code, fund_name, "
                        "shares, market_value, recorded_at) "
                        "VALUES (999, '100001', '无主组合', 1.0, 100.0, 't')")
        con.execute("INSERT INTO portfolio_snapshot (portfolio_id, snapshot_date, created_at) "
                    "VALUES (1, '2026-01-01', 't')")
        con.execute("INSERT INTO portfolio_snapshot_holding (snapshot_id, fund_code, "
                    "fund_name, market_value, recorded_at) "
                    "VALUES (1, '100001', '测试', 100.0, 't')")
        con.execute("DELETE FROM portfolio WHERE portfolio_id=1")
        assert con.execute("SELECT COUNT(*) FROM portfolio_holding").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM portfolio_snapshot").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM portfolio_snapshot_holding").fetchone()[0] == 0
        con.commit()
    finally:
        con.close()
