from __future__ import annotations

from typing import Any

from ov.agent import skills
from ov.agent.instances.ovproc import find_instance
from ov.agent.storage import db
from ov.agent.storage.models import MAX_MEMORY_CHARS

MAX_MEMORY_TOTAL_CHARS = 8000
PROMPT_INTRO = (
    "What you saved to remember in earlier threads. Follow it unless the user says otherwise in this thread. "
    "Facts about an instance can go stale: check one before relying on it."
)


class MemoryStoreError(ValueError):
    pass


def _clean_text(text: str) -> str:
    cleaned = " ".join(str(text).split())
    if not cleaned:
        raise MemoryStoreError("Give the text to remember.")

    if len(cleaned) > MAX_MEMORY_CHARS:
        raise MemoryStoreError(f"Keep a memory to {MAX_MEMORY_CHARS} characters; this one has {len(cleaned)}.")
    return cleaned


def _fits(text: str, excluding: str | None = None) -> None:
    used = db.memory_chars(excluding)
    if used + len(text) > MAX_MEMORY_TOTAL_CHARS:
        raise MemoryStoreError(
            f"Memory is full ({used} of {MAX_MEMORY_TOTAL_CHARS} characters). Forget or merge old memories first."
        )


def _instance_host(instance: str | None) -> str | None:
    if not instance:
        return None

    found = find_instance(instance)
    if found is None:
        raise MemoryStoreError(f"{instance} is not a signed-in instance.")
    return found["host"]


def _skill_name(skill: str | None) -> str | None:
    if not skill:
        return None

    names = [s["name"] for s in skills.list_skills()]
    if skill not in names:
        raise MemoryStoreError(f"No skill named {skill}. Skills: {', '.join(names)}.")
    return skill


def remember(text: str, instance: str | None, skill: str | None, thread_id: str | None) -> dict[str, Any]:
    cleaned = _clean_text(text)
    _fits(cleaned)
    return db.add_memory(cleaned, _instance_host(instance), _skill_name(skill), thread_id)


def rewrite(memory_id: str, text: str) -> None:
    cleaned = _clean_text(text)
    _fits(cleaned, excluding=memory_id)
    if not db.update_memory(memory_id, cleaned):
        raise MemoryStoreError(f"No memory with id {memory_id}.")


def forget(memory_id: str) -> None:
    if not db.delete_memory(memory_id):
        raise MemoryStoreError(f"No memory with id {memory_id}.")


def _line(memory: dict[str, Any]) -> str:
    tags = [
        f"instance {memory['instance']}" if memory["instance"] else "",
        f"skill {memory['skill']}" if memory["skill"] else "",
    ]
    shown = ", ".join(tag for tag in tags if tag)
    return f"- [{memory['id']}] {memory['text']}" + (f" ({shown})" if shown else "")


def prompt_text() -> str:
    memories = db.list_memories()
    if not memories:
        return ""
    return f"\n# Memory\n\n{PROMPT_INTRO}\n\n" + "\n".join(_line(m) for m in memories) + "\n"
