"""阶段 3B-9.19.1 组合迁移 CLI 安全专项测试。

全部使用 tmp_path 临时 SQLite 并将正式数据库路径 monkeypatch 为临时哨兵文件；
不连接/不写入真实 `data/fund_agent.db`。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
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


def _seed_db(path: Path, note: str = "sentinel") -> Path:
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS safety_seed "
                     "(id INTEGER PRIMARY KEY AUTOINCREMENT, note TEXT NOT NULL)")
        conn.execute("INSERT INTO safety_seed(note) VALUES (?)", (note,))
        conn.commit()
    finally:
        conn.close()
    return path


def _fp(path: Path) -> dict:
    st = path.stat()
    h = hashlib.sha256(path.read_bytes()).hexdigest()
    conn = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        conn.close()
    return {"sha256": h, "size": st.st_size, "mtime_ns": st.st_mtime_ns,
            "integrity_check": integrity}


def _tables(path: Path) -> set[str]:
    conn = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        return {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        conn.close()


def _configured(monkeypatch, prod: Path) -> SimpleNamespace:
    sentinel = SimpleNamespace(database_path=prod, data_dir=prod.parent,
                               log_dir=prod.parent, report_dir=prod.parent)
    monkeypatch.setattr(M, "settings", sentinel)
    monkeypatch.setattr(config_module, "settings", sentinel)
    monkeypatch.setattr(db_module, "settings", sentinel)
    return sentinel


def _run(capsys, args: list[str]):
    code = M.main(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


# ================================================================ --apply 显式 --db
def test_apply_without_db_refuses_and_does_not_touch_formal(tmp_path, monkeypatch, capsys):
    prod = _seed_db(tmp_path / "formal_sentinel.db")
    _configured(monkeypatch, prod)
    before = _fp(prod)
    code, out, err = _run(capsys, ["--apply"])
    assert code != 0
    assert "db" in (out + err).lower() or "数据库" in (out + err)
    assert _fp(prod) == before
    assert not ({"portfolio", "portfolio_holding"} & _tables(prod))


@pytest.mark.parametrize("make_alias", ["exact", "relative", "normalized", "hardlink", "junction"])
def test_apply_refuses_every_formal_path_alias(tmp_path, monkeypatch, capsys,
                                                make_alias):
    prod = _seed_db(tmp_path / "formal_sentinel.db")
    _configured(monkeypatch, prod)
    before = _fp(prod)
    backup_dir = tmp_path / f"backup_{make_alias}"
    alias = prod
    junction_dir = None
    if make_alias == "relative":
        alias = Path(os.path.relpath(prod, Path.cwd()))
        # 使用 "./formal_sentinel.db" 形式，工作目录不变
        alias = Path(".") / alias
    elif make_alias == "normalized":
        sub = tmp_path / "subdir"
        sub.mkdir()
        alias = sub / ".." / prod.name
    elif make_alias == "hardlink":
        alias = tmp_path / "formal_hardlink.db"
        os.link(prod, alias)
    elif make_alias == "junction":
        # Windows 普通用户无创建文件符号链接权限时，目录 junction 仍是真实的
        # 路径别名；Path.resolve/samefile 必须识别它映射到同一正式库文件。
        junction_dir = tmp_path / "formal_dir_alias"
        subprocess.run(["cmd", "/c", "mklink", "/J", str(junction_dir), str(tmp_path)],
                       check=True, capture_output=True, text=True)
        alias = junction_dir / prod.name
    try:
        code, out, err = _run(capsys, ["--apply", "--db", str(alias),
                                       "--backup-dir", str(backup_dir)])
        assert code != 0
        assert "正式" in (out + err) or "production" in (out + err).lower() or "禁止" in (out + err)
        assert _fp(prod) == before
        assert not ({"portfolio", "portfolio_holding"} & _tables(prod))
        assert not backup_dir.exists() or not list(backup_dir.iterdir())
    finally:
        if junction_dir is not None and junction_dir.exists():
            subprocess.run(["cmd", "/c", "rmdir", str(junction_dir)],
                           check=False, capture_output=True, text=True)


# ================================================================ ensure 显式路径
def test_ensure_portfolio_schema_without_path_refuses(tmp_path, monkeypatch):
    prod = _seed_db(tmp_path / "formal_sentinel.db")
    _configured(monkeypatch, prod)
    before = _fp(prod)
    with pytest.raises(PM.PortfolioMigrationError):
        PM.ensure_portfolio_schema()
    assert _fp(prod) == before
    assert not ({"portfolio", "portfolio_holding"} & _tables(prod))
    with pytest.raises(PM.PortfolioMigrationError):
        PM.ensure_portfolio_schema("")


# ================================================================ 成功迁移 + 备份验证
def test_apply_temp_db_creates_verified_backup_and_migrates(tmp_path, monkeypatch, capsys):
    prod = _seed_db(tmp_path / "formal_sentinel.db")
    _configured(monkeypatch, prod)
    db = _seed_db(tmp_path / "temp_work.db", "temp-work")
    before = _fp(db)
    prod_before = _fp(prod)
    backup_dir = tmp_path / "backups"
    code, out, err = _run(capsys, ["--apply", "--db", str(db),
                                   "--backup-dir", str(backup_dir)])
    assert code == 0, out + err
    doc = json.loads(out)
    backup = Path(doc["backup"])
    assert backup.exists() and backup.is_file()
    assert backup.resolve() != db.resolve() and backup.resolve() != prod.resolve()
    # 备份可打开、完整性 ok，且保留迁移前数据结构/数据
    assert _fp(backup)["integrity_check"] == "ok"
    conn = sqlite3.connect(f"file:{backup.resolve().as_posix()}?mode=ro", uri=True)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT note FROM safety_seed").fetchone()[0] == "temp-work"
    finally:
        conn.close()
    assert _tables(db) >= {"portfolio", "portfolio_holding",
                           "portfolio_snapshot", "portfolio_snapshot_holding"}
    conn = sqlite3.connect(f"file:{db.resolve().as_posix()}?mode=ro", uri=True)
    try:
        assert conn.execute("SELECT note FROM safety_seed").fetchone()[0] == "temp-work"
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()
    assert _fp(db)["sha256"] != before["sha256"]
    assert _fp(prod) == prod_before  # 正式哨兵未动


def test_apply_corrupt_backup_fails_and_does_not_migrate(tmp_path, monkeypatch, capsys):
    prod = _seed_db(tmp_path / "formal_sentinel.db")
    _configured(monkeypatch, prod)
    db = _seed_db(tmp_path / "temp_work.db", "temp-work")
    before = _fp(db)
    prod_before = _fp(prod)

    def corrupt_copy(src, dst, *args, **kwargs):
        Path(dst).write_bytes(b"this is not a valid sqlite backup")
        return dst

    monkeypatch.setattr(M.shutil, "copy2", corrupt_copy)
    code, out, err = _run(capsys, ["--apply", "--db", str(db),
                                   "--backup-dir", str(tmp_path / "backups")])
    assert code != 0
    assert _fp(db) == before
    assert not ({"portfolio", "portfolio_holding"} & _tables(db))
    assert _fp(prod) == prod_before


def test_apply_backup_copy_failure_fails_and_does_not_migrate(tmp_path, monkeypatch, capsys):
    prod = _seed_db(tmp_path / "formal_sentinel.db")
    _configured(monkeypatch, prod)
    db = _seed_db(tmp_path / "temp_work.db")
    before = _fp(db)
    prod_before = _fp(prod)

    def boom(src, dst, *args, **kwargs):
        raise OSError("simulated disk full")

    monkeypatch.setattr(M.shutil, "copy2", boom)
    code, out, err = _run(capsys, ["--apply", "--db", str(db),
                                   "--backup-dir", str(tmp_path / "backups")])
    assert code != 0
    assert _fp(db) == before
    assert not ({"portfolio", "portfolio_holding"} & _tables(db))
    assert _fp(prod) == prod_before


def test_apply_missing_target_refuses_without_creating_database(tmp_path, monkeypatch, capsys):
    prod = _seed_db(tmp_path / "formal_sentinel.db")
    _configured(monkeypatch, prod)
    prod_before = _fp(prod)
    missing = tmp_path / "missing.db"
    code, out, err = _run(capsys, ["--apply", "--db", str(missing),
                                   "--backup-dir", str(tmp_path / "backups")])
    assert code != 0
    assert not missing.exists()
    assert _fp(prod) == prod_before


# ================================================================ --check 只读
def test_check_is_read_only_and_preserves_fingerprint(tmp_path, monkeypatch, capsys):
    prod = _seed_db(tmp_path / "formal_sentinel.db")
    _configured(monkeypatch, prod)
    before = _fp(prod)
    code, out, err = _run(capsys, ["--check"])
    assert code == 0, out + err
    doc = json.loads(out)
    assert doc["initialized"] is False
    assert _fp(prod) == before
    # 显式临时路径同样只读
    temp = _seed_db(tmp_path / "check_temp.db")
    temp_before = _fp(temp)
    code2, out2, err2 = _run(capsys, ["--check", "--db", str(temp)])
    assert code2 == 0, out2 + err2
    assert json.loads(out2)["initialized"] is False
    assert _fp(temp) == temp_before
    assert _fp(prod) == before


def test_check_does_not_create_missing_database(tmp_path, monkeypatch, capsys):
    prod = _seed_db(tmp_path / "formal_sentinel.db")
    _configured(monkeypatch, prod)
    prod_before = _fp(prod)
    missing = tmp_path / "does_not_exist.db"
    code, out, err = _run(capsys, ["--check", "--db", str(missing)])
    assert code == 0
    assert json.loads(out)["initialized"] is False
    assert not missing.exists()
    assert _fp(prod) == prod_before
