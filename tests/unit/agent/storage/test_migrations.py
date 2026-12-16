from __future__ import annotations

import re
import sqlite3
import uuid
from pathlib import Path

import pytest
from helpers.fixture_files import read_fixture

from ov.agent.storage import db, models

OLDEST_SCHEMA = tuple(s for s in read_fixture("agent_0020.sql").split(";\n") if s.strip())


def _database(home: Path, monkeypatch, statements: tuple[str, ...]) -> Path:
    monkeypatch.setenv("OV_HOME", str(home))
    path = home / "agent" / "agent.db"
    path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as old:
        for statement in statements:
            old.execute(statement)
    old.close()
    return path


def _schema(path: Path) -> dict[tuple[str, str], str]:
    with sqlite3.connect(path) as conn:
        rows = conn.execute(
            "SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    conn.close()
    return {(kind, name): re.sub(r"\s+", " ", sql.replace('"', "")).strip() for kind, name, sql in rows}


def test_a_new_database_is_created_from_the_models_at_head(ov_home, monkeypatch):
    monkeypatch.setenv("OV_HOME", str(ov_home / "fresh"))
    assert db.migrate() is True
    assert db.migrate() is False
    with sqlite3.connect(ov_home / "fresh" / "agent" / "agent.db") as conn:
        assert conn.execute("SELECT version_num FROM alembic_version").fetchall() == [("0026",)]
    conn.close()


def test_the_oldest_supported_database_migrates_to_exactly_the_model_schema(ov_home, monkeypatch):
    migrated = _database(ov_home / "old", monkeypatch, OLDEST_SCHEMA)
    stale = [migrated.with_name("agent.0019.bak.db"), migrated.with_name("agent.0019.bak.db-wal")]
    for path in stale:
        path.write_bytes(b"old")
    db.migrate()
    db.close()

    monkeypatch.setenv("OV_HOME", str(ov_home / "fresh"))
    db.migrate()
    db.close()

    assert _schema(migrated) == _schema(ov_home / "fresh" / "agent" / "agent.db")
    assert (ov_home / "old" / "agent" / "agent.0020.bak.db").exists()
    assert not any(path.exists() for path in stale)


def _ids_by_title() -> dict[str, str]:
    return {t["title"]: t["id"] for t in db.list_threads()}


def test_migrating_renames_events_and_usage_and_links_continued_threads(ov_home, monkeypatch):
    _database(ov_home / "old", monkeypatch, OLDEST_SCHEMA)
    ids = _ids_by_title()
    source, continued = ids["Source"], ids["Source (continued)"]

    assert [e["event"]["type"] for e in db.load_events(source)] == [
        "user_message",
        "agent_message",
        "queue_add",
        "queue_order",
        "queue_remove",
    ]
    assert [e["event"] for e in db.load_events(continued)] == [{"type": "meta", "title": "Source (continued)"}]

    (child,) = [t for t in db.list_threads() if t["id"] == continued]
    assert (child["parentId"], child["origin"]) == (source, "branch")
    assert db.thread_cost(source)["tokens"] == {"input": 4, "cache_read": 4, "output": 2}
    assert db.get_preferences()["maxSteps"] == 40
    assert db.get_preferences()["compactBranches"] is False
    assert db.get_preferences()["boost"] is False
    assert db.get_preferences()["plsql"] is False

    with db._begin() as conn:
        kinds = sorted(conn.exec_driver_sql("SELECT kind FROM usage").scalars().all())
        tables = set(conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'table'").scalars().all())
    assert kinds == ["agent", "title"]
    assert "attachment" not in tables and "finding" not in tables


def _project_key(directory: Path) -> str:
    return Path(directory).name


def test_thread_ids_become_uuid7_and_their_references_folders_and_claude_sessions_follow(ov_home, monkeypatch):
    monkeypatch.setattr("claude_agent_sdk.project_key_for_directory", _project_key)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(ov_home / "claude"))
    mention = r"See [Source](thread:r1), C:\\\\runs\\\\r1\\\\notes.txt and #/thread/r2, not r10"
    event = f'{{"messageId": "a2", "text": "{mention}"}}'
    reference = f"INSERT INTO event VALUES ('r1', 6, 'message', '{event}', 2)"
    called = "INSERT INTO message VALUES ('r1', 2, 'assistant', NULL, '[{\"thread\": \"r1\"}]', NULL, NULL, 2)"
    _database(ov_home / "old", monkeypatch, (*OLDEST_SCHEMA, reference, called))
    runs = ov_home / "old" / "agent" / "runs"
    (runs / "r1").mkdir(parents=True)
    (runs / "r1" / "notes.txt").write_text("kept", encoding="utf-8")
    claude_projects = ov_home / "claude" / "projects"
    (claude_projects / _project_key(runs / "r1")).mkdir(parents=True)
    (claude_projects / _project_key(runs / "r1") / "s1.jsonl").write_text('{"cwd": "runs/r1"}', encoding="utf-8")

    ids = _ids_by_title()
    source, continued = ids["Source"], ids["Source (continued)"]

    assert uuid.UUID(source).version == 7 and source.startswith("00000000-0001-7")
    assert db.load_events(source)[-1]["event"]["text"] == (
        f"See [Source](thread:{source}), C:\\\\runs\\\\{source}\\\\notes.txt and #/thread/{continued}, not r10"
    )
    assert (runs / source / "notes.txt").read_text(encoding="utf-8") == "kept" and not (runs / "r1").exists()
    transcript = (claude_projects / _project_key(runs / source) / "s1.jsonl").read_text(encoding="utf-8")
    assert transcript == f'{{"cwd": "runs/{source}"}}'
    assert db.load_messages(source)[0][2]["tool_calls"] == [{"thread": source}]
    with db._begin() as conn:
        indexes = set(conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'index'").scalars().all())
    assert "event_by_text" in indexes


def test_a_database_older_than_the_oldest_supported_one_is_refused(ov_home, monkeypatch):
    _database(ov_home / "older", monkeypatch, ("CREATE TABLE runs (id TEXT PRIMARY KEY)",))
    with pytest.raises(db.DatabaseTooOld, match="before migrations"):
        db.migrate()


def test_models_match_the_migrations():
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext

    db.list_threads()
    with db._begin() as conn:
        context = MigrationContext.configure(conn, opts={"compare_server_default": True, "compare_type": True})
        diffs = compare_metadata(context, models.Base.metadata)
    assert diffs == []
