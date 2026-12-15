from __future__ import annotations

import hashlib
import os
import re
import uuid
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from claude_agent_sdk import project_key_for_directory

from ov.core.paths import agent_dir

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

RUNS_DIR = "runs"
CLAUDE_HOME_ENV = "CLAUDE_CONFIG_DIR"
CLAUDE_HOME = ".claude"
CLAUDE_PROJECTS = "projects"
RANDOM_BYTES = 10
VERSION = 7
VARIANT = 0b10
RANDOM_A_BITS = 12
RANDOM_B_BITS = 62
ID_CHARS = "[0-9a-z]"
TEXT_EVENTS = "type IN ('user_message', 'agent_message')"
REKEYED = (
    "UPDATE thread SET id = (SELECT new FROM id_map WHERE old = thread.id)",
    "UPDATE thread SET parent_id = (SELECT new FROM id_map WHERE old = thread.parent_id) WHERE parent_id IS NOT NULL",
    "UPDATE event SET thread_id = (SELECT new FROM id_map WHERE old = event.thread_id)",
    "UPDATE message SET thread_id = (SELECT new FROM id_map WHERE old = message.thread_id)",
    "UPDATE usage SET thread_id = (SELECT new FROM id_map WHERE old = usage.thread_id)",
)
REWRITTEN = (("event", "data"), ("message", "content"))


def _uuid7(created_ms: int, old_id: str) -> str:
    random = int.from_bytes(hashlib.sha256(old_id.encode("utf-8")).digest()[:RANDOM_BYTES], "big")
    random_a = random >> (RANDOM_BYTES * 8 - RANDOM_A_BITS)
    random_b = random & ((1 << RANDOM_B_BITS) - 1)
    value = (created_ms << 80) | (VERSION << 76) | (random_a << 64) | (VARIANT << 62) | random_b
    return str(uuid.UUID(int=value))


def _rekey(conn: sa.Connection, mapping: dict[str, str]) -> None:
    conn.exec_driver_sql("CREATE TEMP TABLE id_map (old TEXT PRIMARY KEY, new TEXT NOT NULL)")
    conn.execute(
        sa.text("INSERT INTO id_map (old, new) VALUES (:old, :new)"),
        [{"old": old, "new": new} for old, new in mapping.items()],
    )
    for statement in REKEYED:
        conn.exec_driver_sql(statement)
    conn.exec_driver_sql("DROP TABLE id_map")


def _rewrite_references(conn: sa.Connection, mapping: dict[str, str]) -> None:
    olds = "|".join(re.escape(old) for old in sorted(mapping, key=len, reverse=True))
    reference = re.compile(f"(?<!{ID_CHARS})({olds})(?!{ID_CHARS})")

    for table, column in REWRITTEN:
        rows = conn.exec_driver_sql(f"SELECT rowid, {column} FROM {table} WHERE {column} IS NOT NULL").all()
        changed = []
        for rowid, value in rows:
            rewritten = reference.sub(lambda found: mapping[found.group(1)], value)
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


def _move_folders(mapping: dict[str, str]) -> None:
    runs = agent_dir(RUNS_DIR)
    projects = _claude_projects()
    for old, new in mapping.items():
        old_key = project_key_for_directory(runs / old)
        new_key = project_key_for_directory(runs / new)
        _move(projects / old_key, projects / new_key)
        _move(runs / old, runs / new)


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.exec_driver_sql("SELECT id, created_at FROM thread").all()
    mapping = {old: _uuid7(created, old) for old, created in rows}

    if mapping:
        _rekey(conn, mapping)
        _rewrite_references(conn, mapping)

    op.create_index("event_by_text", "event", ["thread_id", "position"], sqlite_where=sa.text(TEXT_EVENTS))
    _move_folders(mapping)


def downgrade() -> None:
    raise NotImplementedError("This schema cannot be downgraded; restore agent.0023.bak.db instead.")
