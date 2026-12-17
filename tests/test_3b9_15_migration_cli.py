"""阶段 3B-9.15：0B-2.1 显式迁移 CLI 与旧库兼容专项测试。

全部使用 tmp_path 临时 SQLite；不联网、不触碰正式数据库与前瞻资产。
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

from app.fund.ingest import FundIngestor, IngestStats  # noqa: E402
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund.migration_3b9_14 import (  # noqa: E402
    MigrationRequiredError, ensure_aum_report_date_nullable,
)
from app.fund.models import AumRecord  # noqa: E402
from app.fund.repo_base import now_iso  # noqa: E402
from app.fund.repository import FundRepository  # noqa: E402

import app.fund.migration_cli as M  # noqa: E402


OLD_AUM_DDL = """
CREATE TABLE fund_aum_history (
    aum_id INTEGER PRIMARY KEY AUTOINCREMENT,
    fund_id INTEGER REFERENCES fund_master(fund_id) ON DELETE CASCADE,
    share_class_id INTEGER REFERENCES fund_share_classes(share_class_id) ON DELETE CASCADE,
    report_date TEXT NOT NULL,
    aum_total REAL,
    shares_total REAL,
    aum_unit TEXT,
    source TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    announcement_id TEXT,
    announcement_url TEXT,
    evidence_level TEXT,
    disclosed_at TEXT,
    detail TEXT,
    CHECK (fund_id IS NOT NULL OR share_class_id IS NOT NULL)
);
CREATE INDEX idx_fund_aum_report ON fund_aum_history(report_date);
CREATE UNIQUE INDEX uq_fund_aum_natural
    ON fund_aum_history(
        COALESCE(fund_id, -1), COALESCE(share_class_id, -1), report_date, source);
CREATE INDEX idx_fund_aum_evidence ON fund_aum_history(evidence_level);
"""


def _fp(db: Path) -> dict:
    st = db.stat()
    h = hashlib.sha256(db.read_bytes()).hexdigest()
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        conn.close()
    return {"sha256": h, "size": st.st_size, "mtime_ns": st.st_mtime_ns,
            "integrity_check": integrity}


def _rows(db: Path) -> list[tuple]:
    conn = sqlite3.connect(db)
    try:
        return [tuple(r) for r in conn.execute(
            "SELECT * FROM fund_aum_history ORDER BY aum_id").fetchall()]
    finally:
        conn.close()


def _old_db(tmp_path: Path, name: str = "old_migration.db") -> Path:
    """完整基础 schema + 旧 NOT NULL 结构的 fund_aum_history + 2 行历史数据。"""
    db = tmp_path / name
    ensure_fund_schema(db)
    conn = sqlite3.connect(db)
    try:
        conn.execute("DROP TABLE fund_aum_history")
        conn.executescript(OLD_AUM_DDL)
        conn.execute(
            "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
            "lifecycle_status, source, ingested_at) VALUES (1,'099001','迁移测试基金',"
            "'unknown','test','2026-11-19T13:00:00')")
        conn.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, share_class_code, "
            "share_class_name, is_primary, source, ingested_at) "
            "VALUES (1,1,'099001','迁移测试基金',1,'test','2026-11-19T13:00:00')")
        conn.execute(
            "INSERT INTO fund_aum_history (aum_id, fund_id, report_date, aum_total, "
            "shares_total, aum_unit, source, ingested_at, evidence_level, detail) "
            "VALUES (7,1,'2024-03-31',10.0,100.0,'亿元','src_a',"
            "'2026-11-19T13:38:56','C','{\"k\":\"v\"}')")
        conn.execute(
            "INSERT INTO fund_aum_history (aum_id, fund_id, report_date, aum_total, "
            "aum_unit, source, ingested_at) VALUES (12,1,'2024-12-31',20.0,"
            "'亿元','src_a','2026-11-19T13:38:57')")
        conn.commit()
    finally:
        conn.close()
    return db


def _run(capsys, args: list[str]) -> tuple[int, str]:
    code = M.main(args)
    out = capsys.readouterr().out
    return code, out


def _schema(db: Path) -> dict:
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        info = {r[1]: {"notnull": r[3], "type": r[2]} for r in conn.execute(
            "PRAGMA table_info(fund_aum_history)").fetchall()}
        indexes = {r[0]: (r[1] or "") for r in conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='index' "
            "AND tbl_name='fund_aum_history'").fetchall()}
        return {"columns": info, "indexes": indexes}
    finally:
        conn.close()


# ================================================================ 1. --check
def test_check_detects_old_not_null_schema_without_modifying(tmp_path, capsys):
    db = _old_db(tmp_path)
    before = _fp(db)
    code, out = _run(capsys, ["--check", "--db", str(db)])
    assert code == 0
    doc = json.loads(out)
    assert doc["action"] == "check"
    assert doc["needs_migration"] is True
    assert doc["report_date_notnull"] is True
    assert doc["rows"] == 2
    assert "report_date_notnull" in doc["reasons"]
    assert "unique_index_missing_coalesce_report_date" in doc["reasons"]
    assert doc["fingerprint"]["sha256"] == before["sha256"]
    assert _fp(db) == before


# ================================================================ 2. --dry-run
def test_dry_run_shows_plan_and_changes_no_database_bytes(tmp_path, capsys):
    db = _old_db(tmp_path)
    before = _fp(db)
    rows_before = _rows(db)
    code, out = _run(capsys, ["--dry-run", "--db", str(db)])
    assert code == 0
    doc = json.loads(out)
    assert doc["action"] == "dry_run"
    assert doc["needs_migration"] is True
    assert doc["changed"] is False
    assert isinstance(doc["plan"], list) and doc["plan"]
    plan_text = "\n".join(doc["plan"])
    assert "fund_aum_history" in plan_text
    assert "report_date" in plan_text
    assert "COALESCE(report_date" in plan_text
    assert _fp(db) == before
    assert _rows(db) == rows_before
    assert _schema(db)["columns"]["report_date"]["notnull"] == 1


# ================================================================ 3. 默认不迁移
def test_default_and_help_do_not_migrate(tmp_path, capsys):
    db = _old_db(tmp_path)
    before = _fp(db)
    code, out = _run(capsys, ["--db", str(db)])
    assert code == 0
    assert "usage" in out.lower() or "用法" in out
    assert _fp(db) == before

    with pytest.raises(SystemExit) as exc:
        M.main(["--help"])
    assert exc.value.code == 0
    help_text = capsys.readouterr().out
    for token in ("--check", "--dry-run", "--apply", "--verify", "--db"):
        assert token in help_text
    assert "备份" in help_text or "backup" in help_text.lower()
    assert _fp(db) == before


# ================================================================ 4-8. --apply 成功与数据保留
def test_apply_on_temp_old_db_migrates_with_backup_and_verification(tmp_path, capsys):
    db = _old_db(tmp_path)
    before = _fp(db)
    rows_before = _rows(db)
    cols_before = list(_schema(db)["columns"].keys())

    code, out = _run(capsys, ["--apply", "--db", str(db)])
    assert code == 0, out
    doc = json.loads(out)
    assert doc["action"] == "apply"
    assert doc["changed"] is True
    assert doc["already_migrated"] is False
    assert doc["rows_before"] == 2 and doc["rows_after"] == 2
    assert doc["verification"]["passed"] is True
    assert doc["verification"]["rows_preserved"] is True
    assert doc["verification"]["schema_ok"] is True
    assert doc["verification"]["indexes_ok"] is True
    assert doc["verification"]["integrity_check"] == "ok"
    assert doc["before"]["sha256"] == before["sha256"]
    assert doc["before"]["size"] == before["size"]
    assert doc["before"]["mtime_ns"] == before["mtime_ns"]
    after = _fp(db)
    assert doc["after"]["sha256"] == after["sha256"]
    assert doc["after"]["size"] == after["size"]
    assert doc["after"]["mtime_ns"] == after["mtime_ns"]
    assert doc["after"]["integrity_check"] == "ok"
    assert after["sha256"] != before["sha256"]

    backup = Path(doc["backup"])
    assert backup.exists() and backup.is_file()
    assert backup.resolve() != db.resolve()
    # 备份可读且保留迁移前旧结构与全部行
    bconn = sqlite3.connect(f"file:{backup.as_posix()}?mode=ro", uri=True)
    try:
        assert bconn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        b_info = {r[1]: r for r in bconn.execute("PRAGMA table_info(fund_aum_history)")}
        assert b_info["report_date"][3] == 1
        b_rows = [tuple(r) for r in bconn.execute(
            "SELECT * FROM fund_aum_history ORDER BY aum_id").fetchall()]
    finally:
        bconn.close()
    assert b_rows == rows_before

    # 迁移后结构、索引、数据全部正确
    schema = _schema(db)
    assert schema["columns"]["report_date"]["notnull"] == 0
    assert list(schema["columns"].keys()) == cols_before
    assert "COALESCE(report_date" in schema["indexes"]["uq_fund_aum_natural"]
    assert "idx_fund_aum_report" in schema["indexes"]
    assert "idx_fund_aum_evidence" in schema["indexes"]
    assert _rows(db) == rows_before
    assert [r[0] for r in _rows(db)] == [7, 12]
    # 新插入 aum_id 延续历史最大值
    conn = sqlite3.connect(db)
    try:
        cur = conn.execute(
            "INSERT INTO fund_aum_history (fund_id, report_date, aum_total, aum_unit, "
            "source, ingested_at) VALUES (1,NULL,30.0,'亿元','src_b',?)", (now_iso(),))
        assert cur.lastrowid > 12
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO fund_aum_history (fund_id, report_date, aum_total, aum_unit, "
                "source, ingested_at) VALUES (1,NULL,31.0,'亿元','src_b',?)", (now_iso(),))
    finally:
        conn.close()

    # --verify 成功；--check 不再要求迁移
    code, out = _run(capsys, ["--verify", "--db", str(db)])
    assert code == 0
    v = json.loads(out)
    assert v["action"] == "verify" and v["verified"] is True
    assert v["checks"]["report_date_nullable"] is True
    assert v["checks"]["unique_index_ok"] is True
    code, out = _run(capsys, ["--check", "--db", str(db)])
    assert code == 0
    c = json.loads(out)
    assert c["needs_migration"] is False


def test_apply_second_time_is_noop_and_does_not_change_bytes(tmp_path, capsys):
    db = _old_db(tmp_path)
    code, out = _run(capsys, ["--apply", "--db", str(db)])
    assert code == 0
    first = json.loads(out)
    fp1 = _fp(db)
    code, out = _run(capsys, ["--apply", "--db", str(db)])
    assert code == 0
    second = json.loads(out)
    assert second["changed"] is False
    assert second["already_migrated"] is True
    assert _fp(db) == fp1
    assert second["before"]["sha256"] == fp1["sha256"]


def test_migrated_temp_db_accepts_null_report_date_and_unknown_is_idempotent(tmp_path, capsys):
    db = _old_db(tmp_path)
    code, _ = _run(capsys, ["--apply", "--db", str(db)])
    assert code == 0
    ing = FundIngestor(db)
    stats = IngestStats()
    # 第一次未知报告期 → 写入 NULL
    assert ing.ingest_aum("099001", 1, aum_total=33.0, report_date=None, stats=stats) == 1
    rows = _rows(db)
    null_rows = [r for r in rows if r[3] is None]
    assert len(null_rows) == 1
    assert null_rows[0][0] > 12
    first_id = null_rows[0][0]
    # 重复写入同基金/来源未知报告期 → 幂等，不新增、不覆盖
    assert ing.ingest_aum("099001", 1, aum_total=99.0, report_date="", stats=stats) == 1
    rows2 = _rows(db)
    assert len(rows2) == len(rows) == 3
    null_rows2 = [r for r in rows2 if r[3] is None]
    assert len(null_rows2) == 1 and null_rows2[0][0] == first_id
    assert null_rows2[0][4] == pytest.approx(33.0)
    # latest_aum 不会把未知报告期当最新
    repo = FundRepository(db)
    latest = repo.latest_aum(1)
    assert latest is not None and latest["report_date"] == "2024-12-31"


def test_backup_can_be_restored_to_old_state(tmp_path, capsys):
    db = _old_db(tmp_path)
    rows_before = _rows(db)
    code, out = _run(capsys, ["--apply", "--db", str(db)])
    assert code == 0
    doc = json.loads(out)
    backup = Path(doc["backup"])
    assert _schema(db)["columns"]["report_date"]["notnull"] == 0
    # 显式 --restore：恢复到迁移前旧结构与旧行
    code, out = _run(capsys, ["--restore", str(backup), "--db", str(db)])
    assert code == 0, out
    r = json.loads(out)
    assert r["action"] == "restore" and r["restored"] is True
    assert _schema(db)["columns"]["report_date"]["notnull"] == 1
    assert _rows(db) == rows_before
    assert _fp(db)["integrity_check"] == "ok"
    # 恢复后再 --verify 应报告尚未迁移
    code, out = _run(capsys, ["--verify", "--db", str(db)])
    assert code == 1
    v = json.loads(out)
    assert v["verified"] is False


# ================================================================ 9. 失败回滚
def test_apply_failure_rolls_back_and_restores_backup(tmp_path, capsys, monkeypatch):
    db = _old_db(tmp_path)
    before = _fp(db)
    rows_before = _rows(db)
    real_migrate = M.ensure_aum_report_date_nullable

    def boom(conn):
        real_migrate(conn)
        raise RuntimeError("injected migration failure")

    monkeypatch.setattr(M, "ensure_aum_report_date_nullable", boom)
    code, out = _run(capsys, ["--apply", "--db", str(db)])
    assert code != 0
    doc = json.loads(out)
    assert doc["action"] == "apply"
    assert doc["changed"] is False
    assert doc["failed"] is True
    assert "injected migration failure" in doc["error"]
    assert doc["restored"] is True
    assert Path(doc["backup"]).exists()
    # 逻辑与结构均回到迁移前
    assert _schema(db)["columns"]["report_date"]["notnull"] == 1
    assert _rows(db) == rows_before
    assert _fp(db)["integrity_check"] == "ok"
    assert _fp(db)["sha256"] == before["sha256"]
    # 没有遗留旧临时表
    conn = sqlite3.connect(db)
    try:
        names = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        conn.close()
    assert "fund_aum_history__0b2_old" not in names


# ================================================================ 10-11. 新库无需迁移
def test_fresh_new_schema_needs_no_migration_and_apply_is_noop(tmp_path, capsys):
    db = tmp_path / "fresh.db"
    ensure_fund_schema(db)
    ensure_3b4_4_schema(db)
    before = _fp(db)
    code, out = _run(capsys, ["--check", "--db", str(db)])
    assert code == 0
    assert json.loads(out)["needs_migration"] is False
    code, out = _run(capsys, ["--verify", "--db", str(db)])
    assert code == 0 and json.loads(out)["verified"] is True
    code, out = _run(capsys, ["--apply", "--db", str(db)])
    assert code == 0
    doc = json.loads(out)
    assert doc["changed"] is False and doc["already_migrated"] is True
    assert _fp(db) == before


# ================================================================ 隐式迁移与旧库兼容
def test_ensure_3b4_4_schema_does_not_implicitly_migrate_old_db(tmp_path):
    db = _old_db(tmp_path)
    rows_before = _rows(db)
    assert _schema(db)["columns"]["report_date"]["notnull"] == 1
    ensure_3b4_4_schema(db)
    # 3b4_4 schema 补列入口不再自动重建 report_date；旧库保持旧结构
    assert _schema(db)["columns"]["report_date"]["notnull"] == 1
    assert _rows(db) == rows_before
    # 仍被检查为需要迁移（没有隐式迁移）
    from app.fund.migration_3b9_14 import inspect_aum_report_date
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        assert inspect_aum_report_date(conn)["needs_migration"] is True
    finally:
        conn.close()


def test_add_aum_on_old_schema_null_raises_clear_migration_required(tmp_path):
    db = _old_db(tmp_path)
    before = _fp(db)
    rows_before = _rows(db)
    ing = FundIngestor(db)
    with pytest.raises(MigrationRequiredError) as exc:
        ing.ingest_aum("099001", 1, aum_total=55.0, report_date=None, stats=IngestStats())
    msg = str(exc.value)
    assert "migration_cli" in msg and "--apply" in msg
    assert _fp(db) == before
    assert _rows(db) == rows_before
    # 旧库上明确报告期仍可正常写入（不强制迁移才能做非 NULL 写入）
    n = ing.ingest_aum("099001", 1, aum_total=66.0, report_date="2024-06-30",
                       stats=IngestStats())
    assert n == 1
    rows = _rows(db)
    assert len(rows) == 3
    assert rows[-1][3] == "2024-06-30"


def test_apply_refuses_missing_aum_table(tmp_path, capsys):
    db = tmp_path / "empty.db"
    sqlite3.connect(db).close()
    before = _fp(db)
    code, out = _run(capsys, ["--apply", "--db", str(db)])
    assert code != 0
    doc = json.loads(out)
    assert doc["failed"] is True and doc["changed"] is False
    assert _fp(db) == before
