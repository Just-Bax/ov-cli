from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from claude_agent_sdk import project_key_for_directory

from ov.core.ids import uuid7_at
from ov.core.paths import agent_dir

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

RUNS_DIR = "runs"
CLAUDE_HOME_ENV = "CLAUDE_CONFIG_DIR"
CLAUDE_HOME = ".claude"
CLAUDE_PROJECTS = "projects"
TRANSCRIPTS = "*.jsonl"
ID_CHARS = "[0-9a-z]"
TEXT_EVENTS = "type IN ('user_message', 'agent_message')"
REKEYED = (
    "UPDATE thread SET id = (SELECT new FROM id_map WHERE old = thread.id)",
    "UPDATE thread SET parent_id = (SELECT new FROM id_map WHERE old = thread.parent_id) WHERE parent_id IS NOT NULL",
    "UPDATE event SET thread_id = (SELECT new FROM id_map WHERE old = event.thread_id)",
    "UPDATE message SET thread_id = (SELECT new FROM id_map WHERE old = message.thread_id)",
    "UPDATE usage SET thread_id = (SELECT new FROM id_map WHERE old = usage.thread_id)",
)
REWRITTEN = (("event", "data"), ("message", "content"), ("message", "tool_calls"))


def _uuid7(created_ms: int, old_id: str) -> str:
    return uuid7_at(created_ms, hashlib.sha256(old_id.encode("utf-8")).digest())


def _rekey(conn: sa.Connection, mapping: dict[str, str]) -> None:
    conn.exec_driver_sql("CREATE TEMP TABLE id_map (old TEXT PRIMARY KEY, new TEXT NOT NULL)")
    conn.execute(
        sa.text("INSERT INTO id_map (old, new) VALUES (:old, :new)"),
        [{"old": old, "new": new} for old, new in mapping.items()],
    )
    for statement in REKEYED:
        conn.exec_driver_sql(statement)
    conn.exec_driver_sql("DROP TABLE id_map")


def _references(mapping: dict[str, str]) -> re.Pattern[str]:
    olds = "|".join(re.escape(old) for old in sorted(mapping, key=len, reverse=True))
    return re.compile(f"(?<!{ID_CHARS})({olds})(?!{ID_CHARS})")


def _rewritten(text: str, reference: re.Pattern[str], mapping: dict[str, str]) -> str:
    return reference.sub(lambda found: mapping[found.group(1)], text)


def _rewrite_references(conn: sa.Connection, mapping: dict[str, str], reference: re.Pattern[str]) -> None:
    for table, column in REWRITTEN:
        rows = conn.exec_driver_sql(f"SELECT rowid, {column} FROM {table} WHERE {column} IS NOT NULL").all()
        changed = []
        for rowid, value in rows:
            rewritten = _rewritten(value, reference, mapping)
            if rewritten != value:
                changed.append({"value": rewritten, "rowid": rowid})
        if changed:
            conn.execute(sa.text(f"UPDATE {table} SET {column} = :value WHERE rowid = :rowid"), changed)


def _claude_projects() -> Path:
    return Path(os.environ.get(CLAUDE_HOME_ENV) or Path.home() / CLAUDE_HOME) / CLAUDE_PROJECTS


def _move(source: Path, target: Path) -> None:
    if not source.exists():
        return
    if target.exists():
        raise RuntimeError(f"Cannot move {source} to {target}: the target already exists.")
    source.rename(target)


def _rewrite_transcripts(folder: Path, reference: re.Pattern[str], mapping: dict[str, str]) -> None:
    for transcript in folder.glob(TRANSCRIPTS):
        text = transcript.read_text(encoding="utf-8")
        rewritten = _rewritten(text, reference, mapping)
        if rewritten != text:
            transcript.write_text(rewritten, encoding="utf-8")


def _move_folders(mapping: dict[str, str], reference: re.Pattern[str]) -> None:
    runs = agent_dir(RUNS_DIR)
    projects = _claude_projects()
    for old, new in mapping.items():
        sessions = projects / project_key_for_directory(runs / new)
        _move(projects / project_key_for_directory(runs / old), sessions)
        _move(runs / old, runs / new)
        if sessions.is_dir():
            _rewrite_transcripts(sessions, reference, mapping)


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.exec_driver_sql("SELECT id, created_at FROM thread").all()
    mapping = {old: _uuid7(created, old) for old, created in rows}

    op.create_index("event_by_text", "event", ["thread_id", "position"], sqlite_where=sa.text(TEXT_EVENTS))
    if not mapping:
        return

    reference = _references(mapping)
    _rekey(conn, mapping)
    _rewrite_references(conn, mapping, reference)
    _move_folders(mapping, reference)


def downgrade() -> None:
    raise NotImplementedError(
        "This schema cannot be downgraded: thread ids, their run folders and Claude session folders were renamed."
    )
