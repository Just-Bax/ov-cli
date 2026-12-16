from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, insert, select, update

from ov.agent.storage.db.clock import now_ms
from ov.agent.storage.db.engine import _begin
from ov.agent.storage.models import Memory
from ov.core.ids import new_id

MEMORY_FIELDS = ("id", "text", "instance", "skill", "threadId", "createdAt", "updatedAt")


def _shown(row: Any) -> dict[str, Any]:
    return dict(
        zip(
            MEMORY_FIELDS,
            (row.id, row.text, row.instance, row.skill, row.thread_id, row.created_at, row.updated_at),
            strict=True,
        )
    )


def list_memories() -> list[dict[str, Any]]:
    with _begin() as conn:
        rows = conn.execute(select(Memory).order_by(Memory.created_at)).all()
    return [_shown(row) for row in rows]


def memory_chars(excluding: str | None = None) -> int:
    query = select(func.coalesce(func.sum(func.length(Memory.text)), 0))
    if excluding is not None:
        query = query.where(Memory.id != excluding)
    with _begin() as conn:
        return int(conn.execute(query).scalar_one())


def add_memory(text: str, instance: str | None, skill: str | None, thread_id: str | None) -> dict[str, Any]:
    now = now_ms()
    values = {"id": new_id(), "text": text, "instance": instance, "skill": skill, "thread_id": thread_id}
    with _begin() as conn:
        conn.execute(insert(Memory).values(created_at=now, updated_at=now, **values))
        row = conn.execute(select(Memory).where(Memory.id == values["id"])).one()
    return _shown(row)


def update_memory(memory_id: str, text: str) -> bool:
    with _begin() as conn:
        result = conn.execute(update(Memory).where(Memory.id == memory_id).values(text=text, updated_at=now_ms()))
    return result.rowcount == 1


def delete_memory(memory_id: str) -> bool:
    with _begin() as conn:
        result = conn.execute(delete(Memory).where(Memory.id == memory_id))
    return result.rowcount == 1
