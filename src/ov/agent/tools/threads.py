from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ov.agent.engine.feed import status_feed
from ov.agent.storage import db
from ov.agent.storage.models import Access, ThreadStatus
from ov.agent.tools.base import (
    Tool,
    ToolContext,
    ToolError,
    brief,
    clip,
    int_param,
    string_param,
)
from ov.core.ids import UUID_PATTERN, new_id

THREAD_ID = re.compile(f"({UUID_PATTERN})\\)?/?$")
MIN_SEARCH_CHARS = 3
LIST_TIME_FORMAT = "%Y-%m-%d %H:%M"
MS_PER_SECOND = 1000
SETTLED_LISTED = 20
MAX_WAIT_SECONDS = 1800
WAIT_POLL_SECONDS = 2
REPLY_CHARS = 4000
SNOOZE_OFF = "off"
BUSY = (ThreadStatus.QUEUED, ThreadStatus.RUNNING)
ACCESS_RANK = {access: rank for rank, access in enumerate(Access)}
OPEN_SCOPES: dict[str, Callable[[dict[str, Any]], bool]] = {
    "open": lambda _: True,
    "active": lambda t: "snoozedUntil" not in t,
    "snoozed": lambda t: "snoozedUntil" in t,
    "pinned": lambda t: bool(t.get("pinned")),
}
SCOPES = (*OPEN_SCOPES, "settled")
ONLY_WHEN_ASKED = "Only when the user asks for it."
MORE_ACCESS = "It has {access} access while this one has {ceiling}."
IN_BROWSER = "The user is working with it in its browser, and a message would let it change things another way."
NO_MORE_ACCESS = (
    "A new thread gets at most {access} access: this thread's own, or read while the user works with you in the "
    "browser. Ask the user to raise it themselves."
)

THREAD_PARAM = string_param("Thread id, a UUID like 0193f6c2-8a1e-7c3b-9d2f-4e5a6b7c8d9e, or its link")
OWN_THREAD_PARAM = string_param("Thread id or link; leave out for this thread")
ACCESS_PARAM = {
    "type": "string",
    "enum": [a.value for a in Access],
    "description": "Changes allowed in the new thread: read, ask, auto or full. At most this thread's access, "
    "which is the default",
}


def _thread_id(raw: Any) -> str:
    found = THREAD_ID.search(str(raw or "").strip())
    if found is None:
        raise ToolError(f"Not a thread id or link: {raw}")
    return found.group(1)


def _target(args: dict[str, Any], ctx: ToolContext) -> Any:
    thread_id = _thread_id(args["thread"]) if args.get("thread") else ctx.id
    run = ctx.threads.get(thread_id)
    if run is None:
        raise ToolError(f"No thread {thread_id}. List the threads with thread_list.")
    return run


def _other(args: dict[str, Any], ctx: ToolContext, action: str) -> Any:
    run = _target(args, ctx)
    if run.id == ctx.id:
        raise ToolError(f"That is this thread; you cannot {action} it from here.")
    return run


def _mention(summary: dict[str, Any]) -> str:
    title = str(summary["title"]).replace("[", "(").replace("]", ")")
    return f"[{title}](thread:{summary['id']})"


def _when(ms: int) -> str:
    return time.strftime(LIST_TIME_FORMAT, time.localtime(ms / MS_PER_SECOND))


def _line(summary: dict[str, Any], ctx: ToolContext) -> str:
    facts = [summary["status"], summary.get("instance") or "no instance", f"updated {_when(summary['updatedAt'])}"]
    if summary["id"] == ctx.id:
        facts.insert(0, "this thread")
    if summary.get("pinned"):
        facts.append("pinned")
    if summary.get("snoozedUntil"):
        facts.append(f"snoozed until {_when(summary['snoozedUntil'])}")
    if summary.get("settled"):
        facts.append("settled")
    if summary.get("attention"):
        facts.append(f"unread: {summary['attention']}")
    return f"- {summary['id']} | {summary['title']} | {' | '.join(facts)}"


def _listed(scope: str) -> list[dict[str, Any]]:
    if scope == "settled":
        return db.list_threads(settled=True, limit=SETTLED_LISTED)

    picked = OPEN_SCOPES[scope]
    return [t for t in db.list_threads(settled=False) if picked(t)]


def _list_threads(args: dict[str, Any], ctx: ToolContext) -> str:
    scope = str(args.get("scope") or "open")
    if scope not in SCOPES:
        raise ToolError(f"scope must be one of: {', '.join(SCOPES)}.")

    found = _listed(scope)
    now = f"Now: {time.strftime(LIST_TIME_FORMAT)} on the user's computer."
    if not found:
        return f"No {scope} threads. {now}"
    return clip(f"{now}\n" + "\n".join(_line(t, ctx) for t in found), ctx, "threads")


def _read_thread(args: dict[str, Any], ctx: ToolContext) -> str:
    return clip(ctx.read_thread(_thread_id(args["thread"])), ctx, "thread")


def _search_threads(args: dict[str, Any], ctx: ToolContext) -> str:
    query = str(args["query"]).strip()
    if len(query) < MIN_SEARCH_CHARS:
        raise ToolError(f"Search for at least {MIN_SEARCH_CHARS} characters.")

    found = [t for t in db.search_threads(query) if t["id"] != ctx.id]
    if not found:
        return f"No other thread mentions {query!r}."

    lines = [
        f"- {t['id']} | {t['title']} | {t.get('instance') or 'no instance'} | {t['status']} | "
        f"{_when(t['updatedAt'])}\n  {t['snippet']}"
        for t in found
    ]
    return clip("\n".join(lines), ctx, "threads")


def _ceiling(ctx: ToolContext) -> Access:
    return Access.READ if ctx.browser.ui_only else ctx.access


def _access(args: dict[str, Any], ctx: ToolContext) -> Access:
    ceiling = _ceiling(ctx)
    wanted = Access(args["access"]) if args.get("access") else ceiling
    if ACCESS_RANK[wanted] > ACCESS_RANK[ceiling]:
        raise ToolError(NO_MORE_ACCESS.format(access=ceiling))
    return wanted


def _from_here(text: str, ctx: ToolContext) -> str:
    return f"{text}\n\n[Sent by the agent of thread {_mention(ctx.state['summary'])}]"


def _create_thread(args: dict[str, Any], ctx: ToolContext) -> str:
    prompt = str(args["prompt"]).strip()
    if not prompt:
        raise ToolError("Give the new thread a prompt.")

    data = {
        "prompt": _from_here(prompt, ctx),
        "instance": str(args.get("instance") or ctx.instance).strip() or None,
        "access": _access(args, ctx),
    }
    run = ctx.threads.create(data, ctx.provider, ctx.model)
    title = str(args.get("title") or "").strip()
    if title:
        run.rename(title)

    summary = run.state["summary"]

    return (
        f"Started thread {summary['id']} ({data['access']} access); it is working on the prompt now. "
        f"Link it as {_mention(summary)}. Follow it with thread_wait or thread_read."
    )


def _check_access(run: Any, ctx: ToolContext) -> None:
    ceiling = _ceiling(ctx)
    reasons = []
    if ACCESS_RANK[run.access] > ACCESS_RANK[ceiling]:
        reasons.append(MORE_ACCESS.format(access=run.access, ceiling=ceiling))
    if run.browser.ui_only:
        reasons.append(IN_BROWSER)
    if not reasons:
        return

    question = f"Send a message to thread {run.id}? {' '.join(reasons)}"
    approval = ctx.ask_approval(question, run.state["summary"]["title"])
    if not approval.approved:
        raise ToolError(f"The user did not let this thread instruct that thread. {approval.note}".strip())


def _send(args: dict[str, Any], ctx: ToolContext) -> str:
    run = _other(args, ctx, "message")
    text = str(args["text"]).strip()
    if not text:
        raise ToolError("Give the message text.")

    _check_access(run, ctx)
    run.follow_up(new_id(), _from_here(text, ctx), [], args.get("steer") is True)
    db.set_settled(run.id, False)
    run.wake()
    status_feed.publish({"kind": "list"})

    summary = run.state["summary"]
    return f"Sent to {_mention(summary)} ({summary['status']}). Follow it with thread_wait or thread_read."


def _snooze_until(value: str) -> int | None:
    if value.lower() == SNOOZE_OFF:
        return None

    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        raise ToolError(f'snooze takes a local time like 2026-12-16 09:00, or "{SNOOZE_OFF}", not {value!r}.') from None

    until = int(moment.timestamp() * MS_PER_SECOND)
    if until <= db.now_ms():
        raise ToolError(f"Snooze until a time after now ({time.strftime(LIST_TIME_FORMAT)}).")
    return until


def _not_waiting(run: Any, action: str) -> None:
    if run.state["summary"]["status"] == ThreadStatus.WAITING:
        raise ToolError(f"Thread {run.id} is waiting for the user to answer it; it cannot be {action} before that.")


def _flag(value: Any, key: str) -> bool:
    if not isinstance(value, bool):
        raise ToolError(f"Give {key} as true or false.")
    return value


def _rename(run: Any, value: Any) -> str:
    run.rename(str(value))
    return f"renamed to {run.state['summary']['title']}"


def _pin(run: Any, value: Any) -> str:
    pinned = _flag(value, "pinned")
    db.set_pinned(run.id, pinned)
    return "pinned" if pinned else "unpinned"


def _snooze(run: Any, value: Any) -> str:
    until = _snooze_until(str(value).strip())
    if until is None:
        run.wake()
        return "woken up"

    _not_waiting(run, "snoozed")
    if run.snooze(until):
        return f"snoozed until {_when(until)} once its turn ends"
    return f"snoozed until {_when(until)}"


def _settle(run: Any, value: Any) -> str:
    settled = _flag(value, "settled")
    if settled:
        _not_waiting(run, "settled")
    db.set_settled(run.id, settled)
    return "settled" if settled else "back in the open list"


CHANGES = {"title": _rename, "pinned": _pin, "snooze": _snooze, "settled": _settle}


def _update(args: dict[str, Any], ctx: ToolContext) -> str:
    run = _target(args, ctx)
    wanted = [(key, change) for key, change in CHANGES.items() if args.get(key) not in (None, "")]
    if not wanted:
        raise ToolError(f"Nothing to change: give {', '.join(CHANGES)}.")

    done = [change(run, args[key]) for key, change in wanted]
    status_feed.publish({"kind": "list"})
    return f"{_mention(run.state['summary'])}: {', '.join(done)}."


def _stop(args: dict[str, Any], ctx: ToolContext) -> str:
    run = _other(args, ctx, "stop")
    if run.state["summary"]["status"] not in (*BUSY, ThreadStatus.WAITING):
        return f"{_mention(run.state['summary'])} is not working ({run.state['summary']['status']})."
    run.stop()
    return f"Stopped {_mention(run.state['summary'])}."


def _last_reply(run: Any) -> str:
    replies = [m["text"] for m in run.state["chat"] if m["role"] == "assistant" and m["text"].strip()]
    if not replies:
        return "(no reply yet)"
    text = replies[-1]
    return text if len(text) <= REPLY_CHARS else f"{text[:REPLY_CHARS]}\n[cut; read the rest with thread_read]"


def _busy(run: Any) -> bool:
    status = run.state["summary"]["status"]
    return status in BUSY or (status != ThreadStatus.WAITING and run.working())


def _wait_seconds(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_WAIT_SECONDS:
        raise ToolError(f"seconds is a whole number from 1 to {MAX_WAIT_SECONDS}.")
    return value


def _wait(args: dict[str, Any], ctx: ToolContext) -> str:
    run = _other(args, ctx, "wait for")
    seconds = _wait_seconds(args.get("seconds", MAX_WAIT_SECONDS))
    deadline = time.monotonic() + seconds
    while _busy(run) and time.monotonic() < deadline:
        ctx.cancel.wait(min(WAIT_POLL_SECONDS, max(deadline - time.monotonic(), 0)))
        ctx.cancel.check()

    summary = run.state["summary"]
    if _busy(run):
        return f"{_mention(summary)} is still {summary['status']} after {seconds}s."
    return f"{_mention(summary)} is {summary['status']}. Its last reply:\n\n{_last_reply(run)}"


TOOLS = [
    Tool(
        "thread_list",
        "List OV Agent threads with their id, title, status, instance, and whether they are pinned, snoozed, "
        "settled or unread. Use it to find a thread the user names by its subject. Read-only.",
        {
            "scope": {
                "type": "string",
                "enum": list(SCOPES),
                "description": "open (default: active and snoozed), active, snoozed, pinned, or settled (latest "
                f"{SETTLED_LISTED})",
            },
        },
        [],
        lambda a: f"list {a.get('scope') or 'open'} threads",
        _list_threads,
        background=False,
    ),
    Tool(
        "thread_read",
        "Read another OV Agent thread the user points you to, by its id or link: its title, instance and status, "
        "every user message, the agent's replies, tool steps, questions, proposed changes and results. Use it to "
        "check what was done there or to carry on from it. Read-only.",
        {"thread": THREAD_PARAM},
        ["thread"],
        lambda a: f"read thread {a.get('thread')}",
        _read_thread,
        background=False,
    ),
    Tool(
        "thread_search",
        "Search every other OV Agent thread by title and by what the user and the agent wrote. Use it before "
        "investigating something that may have been checked already, then open the right thread with thread_read. "
        "Read-only.",
        {"query": string_param("Words to find, like a ticket key, table, rule or error text")},
        ["query"],
        lambda a: f"search threads for {a.get('query')}",
        _search_threads,
        background=False,
    ),
    Tool(
        "thread_create",
        "Start a new OV Agent thread that works on its own prompt in parallel, with this thread's model. Use it "
        "to hand off separate work, one thread per independent task. The prompt is all the new thread knows: say "
        f"the goal, the instance, what is known and what to report. {ONLY_WHEN_ASKED}",
        {
            "prompt": string_param("The first message of the new thread, complete on its own"),
            "title": string_param("Short title, 3 to 8 words; leave out to name it from the prompt"),
            "instance": string_param("Instance for the new thread; default is this thread's"),
            "access": ACCESS_PARAM,
        },
        ["prompt"],
        lambda a: f"start thread: {brief(a.get('title') or a.get('prompt'))}",
        _create_thread,
        background=False,
    ),
    Tool(
        "thread_send",
        "Send a message to another OV Agent thread, as if the user wrote it there. It starts a turn when the "
        "thread is idle and is queued when it is working, unless steer is set. The thread is taken out of "
        f"settled and snoozed. {ONLY_WHEN_ASKED}",
        {
            "thread": THREAD_PARAM,
            "text": string_param("The message, complete on its own"),
            "steer": {"type": "boolean", "description": "Deliver it to the running turn now instead of queueing it"},
        },
        ["thread", "text"],
        lambda a: f"message thread {a.get('thread')}: {brief(a.get('text'))}",
        _send,
        background=False,
    ),
    Tool(
        "thread_update",
        "Organize an OV Agent thread, this one by default: rename it, pin or unpin it, snooze it until a time or "
        "wake it, or settle it (done, moved out of the open list) or reopen it. Give only what changes. "
        f"{ONLY_WHEN_ASKED}",
        {
            "thread": OWN_THREAD_PARAM,
            "title": string_param("New title, 3 to 8 words"),
            "pinned": {"type": "boolean", "description": "Pin to the top of the list, or unpin"},
            "snooze": string_param(
                f'Hide it until this local time, like 2026-12-16 09:00, then it comes back unread; "{SNOOZE_OFF}" '
                "wakes it now"
            ),
            "settled": {"type": "boolean", "description": "true settles the thread, false reopens it"},
        },
        [],
        lambda a: f"update thread {a.get('thread') or 'here'}",
        _update,
        background=False,
    ),
    Tool(
        "thread_stop",
        f"Stop the turn another OV Agent thread is running, like the stop button. {ONLY_WHEN_ASKED}",
        {"thread": THREAD_PARAM},
        ["thread"],
        lambda a: f"stop thread {a.get('thread')}",
        _stop,
        background=False,
    ),
    Tool(
        "thread_wait",
        "Wait until another OV Agent thread finishes its turn, then get its status and last reply. Use it after "
        "thread_create or thread_send when you need the result; run it in the background to keep working meanwhile.",
        {
            "thread": THREAD_PARAM,
            "seconds": int_param(f"How long to wait at most, 1 to {MAX_WAIT_SECONDS}, default {MAX_WAIT_SECONDS}"),
        },
        ["thread"],
        lambda a: f"wait for thread {a.get('thread')}",
        _wait,
    ),
]
