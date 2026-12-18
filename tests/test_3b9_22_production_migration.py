"""阶段 3B-9.22：正式组合迁移授权入口专项测试。

正式数据库路径全部 monkeypatch 为 tmp_path 哨兵文件，不连接/不写真实正式库。
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.config as config_module  # noqa: E402
import app.database.db as db_module  # noqa: E402
import app.portfolio.migration as PM  # noqa: E402
import app.portfolio.migration_cli as M  # noqa: E402

CONFIRM = M.PRODUCTION_CONFIRMATION


def _seed(path: Path, note: str = "seed") -> Path:
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE fund_seed (id INTEGER PRIMARY KEY AUTOINCREMENT, note TEXT NOT NULL)")
        conn.execute("INSERT INTO fund_seed(note) VALUES (?)", (note,))
        conn.commit()
    finally:
        conn.close()
    return path


def _configure(monkeypatch, formal: Path):
    sentinel = SimpleNamespace(database_path=formal, data_dir=formal.parent,
                               log_dir=formal.parent, report_dir=formal.parent)
    monkeypatch.setattr(M, "settings", sentinel)
    monkeypatch.setattr(config_module, "settings", sentinel)
    monkeypatch.setattr(db_module, "settings", sentinel)
    return sentinel


def _fp(path: Path) -> dict:
    st = path.stat()
    return {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "size": st.st_size, "mtime_ns": st.st_mtime_ns}


def _tables(path: Path) -> set[str]:
    conn = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        return {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        conn.close()


def _run(capsys, args):
    code = M.main(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _audit_records(path: Path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _prod_args(db, backup, audit, confirm=CONFIRM):
    args = ["--apply-production", "--db", str(db), "--backup-file", str(backup),
            "--audit-log", str(audit)]
    if confirm is not None:
        args += ["--confirm-production-migration", confirm]
    return args


# ================================================================ 普通 --apply 仍拒绝正式库
def test_ordinary_apply_still_rejects_formal_and_no_backup_override(tmp_path, monkeypatch, capsys):
    formal = _seed_db(tmp_path) if False else _seed(tmp_path / "formal.db")
    _configure(monkeypatch, formal)
    before = _fp(formal)
    code, out, _ = _run(capsys, ["--apply", "--db", str(formal)])
    assert code != 0
    assert _fp(formal) == before and not ({"portfolio"} & _tables(formal))


# ================================================================ 正式入口参数守卫
def test_production_entry_requires_confirmation(tmp_path, monkeypatch, capsys):
    formal = _seed(tmp_path / "formal.db")
    _configure(monkeypatch, formal)
    before = _fp(formal)
    backup = tmp_path / "backup.db"; audit = tmp_path / "audit.jsonl"
    code, out, err = _run(capsys, _prod_args(formal, backup, audit, confirm=None))
    assert code != 0
    assert not backup.exists()
    assert _fp(formal) == before and not ({"portfolio"} & _tables(formal))
    records = _audit_records(audit)
    assert records and records[-1]["result"] in ("rejected", "failed")


def test_production_entry_rejects_wrong_confirmation(tmp_path, monkeypatch, capsys):
    formal = _seed(tmp_path / "formal.db")
    _configure(monkeypatch, formal)
    before = _fp(formal)
    backup = tmp_path / "backup.db"; audit = tmp_path / "audit.jsonl"
    code, out, err = _run(capsys, _prod_args(formal, backup, audit, confirm="YES"))
    assert code != 0
    assert "确认" in out + err or "confirm" in (out + err).lower()
    assert not backup.exists()
    assert _fp(formal) == before and not ({"portfolio"} & _tables(formal))
    assert _audit_records(audit)[-1]["result"] in ("rejected", "failed")


def test_production_entry_requires_explicit_db_backup_and_audit(tmp_path, monkeypatch, capsys):
    formal = _seed(tmp_path / "formal.db")
    _configure(monkeypatch, formal)
    before = _fp(formal)
    for args in (
        ["--apply-production", "--backup-file", str(tmp_path / "b.db"),
         "--audit-log", str(tmp_path / "a.jsonl"),
         "--confirm-production-migration", CONFIRM],
        ["--apply-production", "--db", str(formal),
         "--audit-log", str(tmp_path / "a.jsonl"),
         "--confirm-production-migration", CONFIRM],
        ["--apply-production", "--db", str(formal),
         "--backup-file", str(tmp_path / "b.db"),
         "--confirm-production-migration", CONFIRM],
    ):
        code, out, err = _run(capsys, args)
        assert code != 0
        assert _fp(formal) == before
        assert not ({"portfolio"} & _tables(formal))
    assert not (tmp_path / "b.db").exists()


@pytest.mark.parametrize("kind", ["exact", "relative", "normalized", "hardlink", "junction"])
def test_production_alias_requires_authorization(tmp_path, monkeypatch, capsys, kind):
    formal = _seed(tmp_path / "formal.db")
    _configure(monkeypatch, formal)
    before = _fp(formal)
    alias = formal
    junction_dir = None
    if kind == "relative":
        alias = Path(".") / os.path.relpath(formal, Path.cwd())
    elif kind == "normalized":
        sub = tmp_path / "sub"; sub.mkdir()
        alias = sub / ".." / formal.name
    elif kind == "hardlink":
        alias = tmp_path / "formal_hardlink.db"
        os.link(formal, alias)
    elif kind == "junction":
        junction_dir = tmp_path / "formal_dir_alias"
        subprocess.run(["cmd", "/c", "mklink", "/J", str(junction_dir), str(tmp_path)],
                       check=True, capture_output=True, text=True)
        alias = junction_dir / formal.name
    try:
        backup = tmp_path / f"backup_{kind}.db"
        audit = tmp_path / f"audit_{kind}.jsonl"
        # 无正确确认字符串时，即使显式走正式入口也必须拒绝
        code, out, err = _run(capsys, _prod_args(alias, backup, audit, confirm="WRONG"))
        assert code != 0
        assert not backup.exists()
        assert _fp(formal) == before
        assert not ({"portfolio"} & _tables(formal))
    finally:
        if junction_dir is not None and junction_dir.exists():
            subprocess.run(["cmd", "/c", "rmdir", str(junction_dir)],
                           check=False, capture_output=True, text=True)


# ================================================================ 路径/备份冲突
def test_production_backup_path_cannot_equal_database(tmp_path, monkeypatch, capsys):
    formal = _seed(tmp_path / "formal.db")
    _configure(monkeypatch, formal)
    before = _fp(formal)
    audit = tmp_path / "audit.jsonl"
    for backup in (formal, tmp_path / "sub" / ".." / "formal.db"):
        code, out, err = _run(capsys, _prod_args(formal, backup, audit))
        assert code != 0
        assert _fp(formal) == before
        assert not ({"portfolio"} & _tables(formal))
    assert _audit_records(audit)


def test_production_backup_existing_file_is_not_overwritten(tmp_path, monkeypatch, capsys):
    formal = _seed(tmp_path / "formal.db")
    _configure(monkeypatch, formal)
    backup = tmp_path / "existing_backup.db"
    backup.write_bytes(b"DO NOT OVERWRITE")
    before = _fp(formal); backup_before = backup.read_bytes()
    code, out, err = _run(capsys, _prod_args(formal, backup, tmp_path / "audit.jsonl"))
    assert code != 0
    assert backup.read_bytes() == backup_before
    assert _fp(formal) == before
    assert not ({"portfolio"} & _tables(formal))


# ================================================================ 成功/普通路径/审计
def test_production_entry_on_temp_db_uses_verified_sqlite_backup(tmp_path, monkeypatch, capsys):
    formal = _seed(tmp_path / "formal.db", "formal-untouched")
    _configure(monkeypatch, formal)
    formal_before = _fp(formal)
    target = _seed(tmp_path / "temp_target.db", "temp-work")
    backup = tmp_path / "backups" / "pre_migration_backup.db"
    audit = tmp_path / "audit.jsonl"
    code, out, err = _run(capsys, _prod_args(target, backup, audit))
    assert code == 0, out + err
    doc = json.loads(out)
    assert doc["backup_verified"] is True
    assert Path(doc["backup"]) == backup
    assert doc["verification"]["passed"] is True
    assert _tables(target) >= {"portfolio", "portfolio_holding",
                               "portfolio_snapshot", "portfolio_snapshot_holding"}
    conn = sqlite3.connect(f"file:{backup.resolve().as_posix()}?mode=ro", uri=True)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT note FROM fund_seed").fetchone()[0] == "temp-work"
        assert not ({"portfolio"} & {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")})
    finally:
        conn.close()
    assert _fp(formal) == formal_before
    records = _audit_records(audit)
    assert records and records[-1]["result"] == "success"
    assert records[-1]["backup_verified"] is True


def test_production_entry_authorized_formal_sentinel_succeeds(tmp_path, monkeypatch, capsys):
    formal = _seed(tmp_path / "formal.db", "formal-work")
    _configure(monkeypatch, formal)
    backup = tmp_path / "production_backup.db"
    audit = tmp_path / "audit.jsonl"
    code, out, err = _run(capsys, _prod_args(formal, backup, audit))
    assert code == 0, out + err
    doc = json.loads(out)
    assert doc["is_production_target"] is True
    assert doc["changed"] is True
    assert _tables(formal) >= {"portfolio", "portfolio_holding"}
    assert _audit_records(audit)[-1]["result"] == "success"


def test_production_backup_uses_sqlite_backup_api_and_includes_wal_data(tmp_path, monkeypatch):
    formal = _seed(tmp_path / "formal.db")
    _configure(monkeypatch, formal)
    target = tmp_path / "wal_target.db"
    conn = sqlite3.connect(target)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE fund_seed (id INTEGER PRIMARY KEY, note TEXT)")
        conn.execute("INSERT INTO fund_seed VALUES (1, 'wal-row')")
        conn.commit()
        backup = tmp_path / "wal_backup.db"
        created, verification = M.create_production_backup(target, backup)
        assert created == backup and verification["ok"] is True
        bconn = sqlite3.connect(f"file:{backup.resolve().as_posix()}?mode=ro", uri=True)
        try:
            assert bconn.execute("SELECT note FROM fund_seed").fetchone()[0] == "wal-row"
            assert bconn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            bconn.close()
    finally:
        conn.close()


# ================================================================ 失败回滚/验证失败不报成功
def test_production_migration_failure_rolls_back(tmp_path, monkeypatch, capsys):
    formal = _seed(tmp_path / "formal.db", "formal-work")
    _configure(monkeypatch, formal)
    before = _fp(formal)
    backup = tmp_path / "backup.db"; audit = tmp_path / "audit.jsonl"
    monkeypatch.setattr(PM, "read_migration_sql",
                        lambda: "CREATE TABLE portfolio_probe_half (id INTEGER);\nINVALID SQL;\n")
    code, out, err = _run(capsys, _prod_args(formal, backup, audit))
    assert code != 0
    doc = json.loads(out)
    assert "error" in doc
    assert _fp(formal) == before
    assert not ({"portfolio", "portfolio_probe_half"} & _tables(formal))
    assert backup.exists() and M.verify_backup_file(backup)["ok"] is True
    assert _audit_records(audit)[-1]["result"] == "failed"


def test_production_postverify_failure_restores_and_never_reports_success(tmp_path, monkeypatch, capsys):
    formal = _seed(tmp_path / "formal.db", "formal-work")
    _configure(monkeypatch, formal)
    before = _fp(formal)
    backup = tmp_path / "backup.db"; audit = tmp_path / "audit.jsonl"
    monkeypatch.setattr(M, "_verify_migrated_database",
                        lambda db, before_snapshot: {"passed": False,
                                                     "reasons": ["simulated verification failure"]})
    code, out, err = _run(capsys, _prod_args(formal, backup, audit))
    assert code != 0
    doc = json.loads(out)
    assert "error" in doc and "success" not in doc.get("result", "")
    # 恢复源是 SQLite backup API 生成的备份文件，字节布局不要求与原文件逐字相同；
    # 这里验证逻辑等价：只有原 seed 表、无组合表、完整性 ok、数据仍在。
    assert not ({"portfolio", "portfolio_holding"} & _tables(formal))
    conn = sqlite3.connect(f"file:{formal.resolve().as_posix()}?mode=ro", uri=True)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT note FROM fund_seed").fetchone()[0] == "formal-work"
        assert {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")} == {
            "fund_seed", "sqlite_sequence"}
    finally:
        conn.close()
    assert _audit_records(audit)[-1]["result"] == "failed"


def test_production_entry_second_run_is_idempotent(tmp_path, monkeypatch, capsys):
    formal = _seed(tmp_path / "formal.db")
    _configure(monkeypatch, formal)
    code1, out1, _ = _run(capsys, _prod_args(formal, tmp_path / "b1.db", tmp_path / "a1.jsonl"))
    assert code1 == 0, out1
    after_first = _fp(formal)
    code2, out2, _ = _run(capsys, _prod_args(formal, tmp_path / "b2.db", tmp_path / "a2.jsonl"))
    assert code2 == 0, out2 + _
    doc2 = json.loads(out2)
    assert doc2["changed"] is False
    assert doc2["already_initialized"] is True
    assert _fp(formal) == after_first
