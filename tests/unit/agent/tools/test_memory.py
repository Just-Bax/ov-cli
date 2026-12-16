from __future__ import annotations

import pytest
from helpers.agent import FakeContext

from ov.agent import memory
from ov.agent.storage import db
from ov.agent.tools import tool_named
from ov.agent.tools.base import ToolError


def _save(args, ctx):
    return tool_named("memory_save").handler(args, ctx)


def test_saved_memories_reach_the_prompt_with_their_instance_and_skill(logged_in, tmp_path):
    from ov.agent.engine.prompt import system_prompt
    from ov.agent.storage.models import Access

    ctx = FakeContext(tmp_path)
    ctx.id = "thread-1"
    _save({"text": "  No comma before\n and/or in documents. ", "skill": "writing-for-people"}, ctx)
    _save({"text": "apps3 is a demo system, not production.", "instance": "acme"}, ctx)

    (first, second) = db.list_memories()
    assert (first["text"], first["skill"], first["threadId"]) == (
        "No comma before and/or in documents.",
        "writing-for-people",
        "thread-1",
    )
    assert second["instance"] == "acme.onevizion.test"

    text = system_prompt(Access.READ, "")
    assert f"- [{first['id']}] No comma before and/or in documents. (skill writing-for-people)" in text
    assert "(instance acme.onevizion.test)" in text and text.index("# Memory") < text.index("# Tools by group")


def test_unknown_skills_and_instances_are_refused(logged_in, tmp_path):
    ctx = FakeContext(tmp_path)
    ctx.id = "thread-1"

    with pytest.raises(ToolError, match="No skill named nope"):
        _save({"text": "x", "skill": "nope"}, ctx)
    with pytest.raises(ToolError, match="not a signed-in instance"):
        _save({"text": "x", "instance": "elsewhere.example"}, ctx)
    assert db.list_memories() == []


def test_a_full_memory_asks_to_forget_first(logged_in, tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "MAX_MEMORY_TOTAL_CHARS", 10)
    ctx = FakeContext(tmp_path)
    ctx.id = "thread-1"
    _save({"text": "0123456789"}, ctx)

    with pytest.raises(ToolError, match="Memory is full"):
        _save({"text": "more"}, ctx)

    (saved,) = db.list_memories()
    assert tool_named("memory_forget").handler({"id": saved["id"]}, ctx) == f"Forgot {saved['id']}."
    assert db.list_memories() == []
    with pytest.raises(ToolError, match="No memory"):
        tool_named("memory_forget").handler({"id": saved["id"]}, ctx)
