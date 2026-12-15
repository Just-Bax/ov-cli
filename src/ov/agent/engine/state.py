from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ov.agent.engine.links import tool_instance

State = dict[str, Any]
Stored = dict[str, Any]

MARK_LABEL_CHARS = 160
WINDOWED = (
    "items",
    "chat",
    "tools",
    "changes",
    "grids",
    "questions",
    "logins",
    "edits",
    "compactions",
)
INDEXED = ("items", "chat", "tools", "changes", "grids", "questions", "logins", "edits", "compactions")
PRIVATE = ("session", "positions")
TOOL_DETAIL = ("input", "output")
EDIT_DETAIL = ("before", "after")


def empty_state(summary: dict[str, Any], access: str) -> State:
    return {
        "summary": summary,
        "items": [],
        "tools": [],
        "changes": [],
        "grids": [],
        "edits": [],
        "questions": [],
        "logins": [],
        "compactions": [],
        "chat": [],
        "instances": [summary["instance"]] if summary.get("instance") else [],
        "cases": [],
        "access": access,
        "queued": [],
        "queueHeld": False,
        "steering": [],
        "session": {"id": None, "turns": {}, "spent": 0.0},
        "positions": {collection: {} for collection in INDEXED},
    }


def _key(collection: str, entry: dict[str, Any]) -> str:
    return f"{entry['kind']}:{entry['id']}" if collection == "items" else entry["id"]


def _reindex(state: State, collection: str) -> None:
    state["positions"][collection] = {_key(collection, x): i for i, x in enumerate(state[collection])}


def _find(state: State, collection: str, key: str) -> dict[str, Any] | None:
    index = state["positions"][collection].get(key)
    return None if index is None else state[collection][index]


def _append(state: State, collection: str, entry: dict[str, Any]) -> None:
    state["positions"][collection][_key(collection, entry)] = len(state[collection])
    state[collection].append(entry)


def _upsert(state: State, collection: str, new: dict[str, Any], merge: bool = False) -> None:
    index = state["positions"][collection].get(new["id"])
    if index is None:
        _append(state, collection, new)
        return

    items = state[collection]
    items[index] = {**items[index], **new} if merge else new


def _add_item(state: State, kind: str, item_id: str) -> None:
    if f"{kind}:{item_id}" not in state["positions"]["items"]:
        _append(state, "items", {"kind": kind, "id": item_id})


def _without(messages: list[dict[str, Any]], message_id: str) -> list[dict[str, Any]]:
    return [m for m in messages if m["id"] != message_id]


def _on_status(state: State, stored: Stored) -> None:
    event = stored["event"]
    state["summary"] = {**state["summary"], "status": event["status"], "updatedAt": stored["ts"]}
    if event["status"] == "error":
        state["error"] = event["error"]


def _touch_instance(state: State, instance: str) -> None:
    state["instances"] = [*(i for i in state["instances"] if i != instance), instance]


def _add_case(state: State, key: str, url: str) -> None:
    if any(case["key"] == key for case in state["cases"]):
        return
    state["cases"].append({"key": key, "url": url})
    state["summary"].setdefault("caseKey", key)
    state.setdefault("caseUrl", url)


def _on_meta(state: State, stored: Stored) -> None:
    event = stored["event"]
    for key in ("title", "instance"):
        if event.get(key) is not None:
            state["summary"][key] = event[key]
    if event.get("instance"):
        _touch_instance(state, event["instance"])

    if event.get("caseKey"):
        _add_case(state, event["caseKey"], event["caseUrl"])

    if event.get("session"):
        _on_session(state["session"], event["session"])


def _on_session(session: dict[str, Any], anchor: dict[str, Any]) -> None:
    if anchor["id"] != session["id"]:
        session["spent"] = 0.0
    session["id"] = anchor["id"]
    if anchor.get("turn"):
        session["turns"][anchor["turn"]] = anchor
    if anchor.get("spent") is not None:
        session["spent"] = anchor["spent"]


def _on_tool(state: State, stored: Stored) -> None:
    tool = stored["event"]["tool"]
    _upsert(state, "tools", tool, merge=True)
    _add_item(state, "tool", tool["id"])
    instance = tool_instance(tool)
    if instance:
        _touch_instance(state, instance)


def _streamed_message(state: State, stored: Stored) -> dict[str, Any]:
    event = stored["event"]
    found = _find(state, "chat", event["messageId"])
    if found is not None:
        return found

    message = {"id": event["messageId"], "role": "assistant", "text": "", "ts": stored["ts"]}
    _append(state, "chat", message)
    return message


def _on_text(state: State, stored: Stored) -> None:
    message = _streamed_message(state, stored)
    message["text"] += stored["event"]["delta"]
    _add_item(state, "text", message["id"])


def _on_reasoning(state: State, stored: Stored) -> None:
    message = _streamed_message(state, stored)
    message["reasoning"] = message.get("reasoning", "") + stored["event"]["delta"]
    _add_item(state, "text", message["id"])


def _on_agent_message(state: State, stored: Stored) -> None:
    event = stored["event"]
    message = _find(state, "chat", event["messageId"])
    if message is not None:
        message["text"] = event["text"]
    else:
        message = {
            "id": event["messageId"],
            "role": "assistant",
            "text": event["text"],
            "ts": event.get("ts", stored["ts"]),
        }
        _append(state, "chat", message)

    if event.get("links"):
        message["links"] = event["links"]

    if event.get("reasoning"):
        message["reasoning"] = event["reasoning"]

    _add_item(state, "text", event["messageId"])


def _on_user_message(state: State, stored: Stored) -> None:
    message = stored["event"]["message"]
    state["queued"] = _without(state["queued"], message["id"])
    if not message.get("steer"):
        state["steering"] = [i for i in state["steering"] if i != message["id"]]
    if message["id"] in state["positions"]["chat"]:
        state["chat"] = [*_without(state["chat"], message["id"]), message]
        _reindex(state, "chat")
    else:
        _append(state, "chat", message)
    _add_item(state, "user", message["id"])


def _on_outcome(state: State, stored: Stored) -> None:
    state["outcome"], state["outcomeId"] = stored["event"]["outcome"], f"o{stored['seq']}"
    _add_item(state, "outcome", state["outcomeId"])


def _upserter(kind: str, collection: str) -> Callable[[State, Stored], None]:
    def apply(state: State, stored: Stored) -> None:
        entry = stored["event"][kind]
        _upsert(state, collection, entry)
        _add_item(state, kind, entry["id"])

    return apply


def _on_grid(state: State, stored: Stored) -> None:
    grid = stored["event"]["grid"]
    _upsert(state, "grids", grid, merge=True)
    _add_item(state, "grid", grid["id"])


def _on_edit(state: State, stored: Stored) -> None:
    _upsert(state, "edits", stored["event"]["edit"])


def _on_queue_add(state: State, stored: Stored) -> None:
    message = stored["event"]["message"]
    if message["id"] in state["positions"]["chat"]:
        return

    queued = state["queued"]
    at = next((i for i, m in enumerate(queued) if m["id"] == message["id"]), None)
    if at is None:
        queued.append(message)
    else:
        queued[at] = message


def _on_queue_order(state: State, stored: Stored) -> None:
    event = stored["event"]
    by_id = {m["id"]: m for m in state["queued"]}
    state["queued"] = [by_id[i] for i in event["order"] if i in by_id]
    state["queueHeld"] = event["held"]
    state["steering"] = event["steering"]


def _on_queue_remove(state: State, stored: Stored) -> None:
    state["queued"] = _without(state["queued"], stored["event"]["id"])


def _on_rewind(state: State, stored: Stored) -> None:
    item_id = stored["event"]["itemId"]
    index = next((i for i, x in enumerate(state["items"]) if x["kind"] == "user" and x["id"] == item_id), -1)
    if index < 0:
        return

    state["items"] = state["items"][:index]
    keep = {f"{x['kind']}:{x['id']}" for x in state["items"]}
    state["chat"] = [m for m in state["chat"] if f"{'user' if m['role'] == 'user' else 'text'}:{m['id']}" in keep]
    _reindex(state, "items")
    _reindex(state, "chat")

    if not (state.get("outcomeId") and f"outcome:{state['outcomeId']}" in keep):
        state.pop("outcome", None)
        state.pop("outcomeId", None)


def _on_access(state: State, stored: Stored) -> None:
    state["access"] = stored["event"]["access"]


def _on_browser(state: State, stored: Stored) -> None:
    state["browser"] = {**state.get("browser", {}), **stored["event"]["browser"]}


def _on_context(state: State, stored: Stored) -> None:
    state["context"] = stored["event"]["context"]


_REDUCERS: dict[str, Callable[[State, Stored], None]] = {
    "status": _on_status,
    "meta": _on_meta,
    "tool": _on_tool,
    "text": _on_text,
    "reasoning": _on_reasoning,
    "agent_message": _on_agent_message,
    "user_message": _on_user_message,
    "change": _upserter("change", "changes"),
    "grid": _on_grid,
    "edit": _on_edit,
    "outcome": _on_outcome,
    "question": _upserter("question", "questions"),
    "login": _upserter("login", "logins"),
    "queue_add": _on_queue_add,
    "queue_remove": _on_queue_remove,
    "queue_order": _on_queue_order,
    "rewind": _on_rewind,
    "access": _on_access,
    "browser": _on_browser,
    "compact": _upserter("compact", "compactions"),
    "context": _on_context,
}


def reduce(state: State, stored: Stored) -> State:
    reducer = _REDUCERS.get(stored["event"]["type"])
    if reducer is not None:
        reducer(state, stored)
    return state


def _brief(entry: dict[str, Any], detail: tuple[str, ...]) -> dict[str, Any]:
    if not any(entry.get(key) for key in detail):
        return entry
    return {**{k: v for k, v in entry.items() if k not in detail}, "lazy": True}


def _turn_starts(items: list[dict[str, Any]]) -> list[int]:
    starts = [i for i, item in enumerate(items) if item["kind"] == "user"]
    return starts if starts and starts[0] == 0 else [0, *starts]


def _agent_label(state: State, part: list[dict[str, Any]], chat: dict[str, dict[str, Any]]) -> str:
    texts = [chat[x["id"]]["text"].strip() for x in part if x["kind"] == "text" and x["id"] in chat]
    changes = {c["id"]: c["title"] for c in state["changes"]}
    titles = [changes[x["id"]] for x in part if x["kind"] == "change" and x["id"] in changes]
    return ("\n\n".join(t for t in texts if t) or "\n".join(titles) or "Working")[:MARK_LABEL_CHARS]


def outline(state: State, end: int) -> list[dict[str, Any]]:
    items = state["items"]
    chat = {m["id"]: m for m in state["chat"]}
    starts = [s for s in _turn_starts(items) if s < end]
    marks: list[dict[str, Any]] = []

    for index, start in enumerate(starts):
        stop = starts[index + 1] if index + 1 < len(starts) else end
        part = items[start:stop]
        if part and part[0]["kind"] == "user" and part[0]["id"] in chat:
            label = chat[part[0]["id"]]["text"][:MARK_LABEL_CHARS]
            marks.append({"kind": "user", "start": start, "label": label})
        rest = [x for x in part if x["kind"] != "user"]
        if rest:
            marks.append({"kind": "agent", "start": start, "label": _agent_label(state, rest, chat)})

    return marks


def window(state: State, end: int, turns: int) -> State:
    items = state["items"]
    starts = [s for s in _turn_starts(items) if s < end]
    start = starts[-turns] if len(starts) > turns else 0
    part = items[start:end]
    keys = {(x["kind"], x["id"]) for x in part}

    return {
        "items": part,
        "start": start,
        "chat": [m for m in state["chat"] if ("user" if m["role"] == "user" else "text", m["id"]) in keys],
        "tools": [_brief(t, TOOL_DETAIL) for t in state["tools"] if ("tool", t["id"]) in keys],
        "changes": [c for c in state["changes"] if ("change", c["id"]) in keys],
        "grids": [g for g in state["grids"] if ("grid", g["id"]) in keys],
        "questions": [q for q in state["questions"] if ("question", q["id"]) in keys],
        "logins": [x for x in state["logins"] if ("login", x["id"]) in keys],
        "compactions": [c for c in state["compactions"] if ("compact", c["id"]) in keys],
        "outline": outline(state, start),
    }


def snapshot(state: State, turns: int) -> State:
    return {
        **{k: v for k, v in state.items() if k not in WINDOWED and k not in PRIVATE},
        **window(state, len(state["items"]), turns),
        "edits": [_brief(e, EDIT_DETAIL) for e in state["edits"]],
    }


def details(state: State, tool_ids: set[str], edit_ids: set[str]) -> dict[str, Any]:
    return {
        "tools": {t["id"]: {k: t.get(k) for k in TOOL_DETAIL} for t in state["tools"] if t["id"] in tool_ids},
        "edits": {e["id"]: {k: e.get(k) for k in EDIT_DETAIL} for e in state["edits"] if e["id"] in edit_ids},
    }


def question_text(question: dict[str, Any]) -> str:
    asked = [question["question"]] if question["kind"] == "approval" else [i["question"] for i in question["items"]]
    return " ".join([*asked, *question.get("answers", []), question.get("note", "")]).strip()


def _searchable(state: State) -> dict[tuple[str, str], str]:
    texts: dict[tuple[str, str], str] = {}
    for message in state["chat"]:
        texts[("user" if message["role"] == "user" else "text", message["id"])] = message["text"]
    for change in state["changes"]:
        texts[("change", change["id"])] = " ".join(
            change.get(k) or "" for k in ("title", "what", "why", "how", "after")
        )
    for question in state["questions"]:
        texts[("question", question["id"])] = question_text(question)
    for grid in state["grids"]:
        texts[("grid", grid["id"])] = grid["title"]

    outcome = state.get("outcome")
    if outcome and state.get("outcomeId"):
        parts = [outcome.get("reply") or "", *(f"{i['title']} {i['summary']}" for i in outcome.get("issues") or [])]
        texts[("outcome", state["outcomeId"])] = " ".join(parts)

    return texts


def search(state: State, query: str) -> list[int]:
    wanted = query.casefold()
    texts = _searchable(state)
    return [
        index
        for index, item in enumerate(state["items"])
        if wanted in texts.get((item["kind"], item["id"]), "").casefold()
    ]
