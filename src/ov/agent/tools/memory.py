from __future__ import annotations

from typing import Any

from ov.agent import memory
from ov.agent.tools.base import Tool, ToolContext, ToolError, brief, string_param


def _save(args: dict[str, Any], ctx: ToolContext) -> str:
    try:
        saved = memory.remember(str(args.get("text") or ""), args.get("instance"), args.get("skill"), ctx.id)
    except memory.MemoryStoreError as exc:
        raise ToolError(str(exc)) from None
    return f"Saved to memory as {saved['id']}."


def _forget(args: dict[str, Any], _ctx: ToolContext) -> str:
    memory_id = str(args.get("id") or "").strip()
    try:
        memory.forget(memory_id)
    except memory.MemoryStoreError as exc:
        raise ToolError(str(exc)) from None
    return f"Forgot {memory_id}."


TOOLS = [
    Tool(
        "memory_save",
        "Save one short fact to remember in every later thread: a correction or preference the user gave about how "
        "you work or write, or a fact about an instance worth keeping. Save when the user corrects you, states a "
        "preference, or says to remember something. One fact per call, in plain words the user would use, never a "
        "secret, a password or a token. Tie it to the instance or the skill it is about when there is one. Memories "
        "you already saved are listed in the prompt under Memory; do not save the same thing twice, and to change "
        "one, forget it and save the new text.",
        {
            "text": string_param("The fact, one or two sentences"),
            "instance": string_param("The instance it is about, if any"),
            "skill": string_param("The skill name it refines, if any, such as writing-for-people"),
        },
        ["text"],
        lambda a: brief(f"remember: {a.get('text', '')}"),
        _save,
        background=False,
    ),
    Tool(
        "memory_forget",
        "Forget a saved memory by its id, when the user says it is wrong or no longer holds, or to replace it with "
        "a corrected one.",
        {"id": string_param("The memory id from the Memory list in the prompt")},
        ["id"],
        lambda a: brief(f"forget memory {a.get('id', '')}"),
        _forget,
        background=False,
    ),
]
