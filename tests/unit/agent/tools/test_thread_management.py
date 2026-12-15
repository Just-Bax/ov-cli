from __future__ import annotations

import pytest
from helpers.agent import wait_done, wait_for

from ov.agent.integrations.copilot import StreamResult
from ov.agent.storage import db
from ov.agent.tools import tool_named
from ov.agent.tools.base import Approval, ToolError

REPLY = "Checked the rule."


@pytest.fixture
def agent(logged_in, monkeypatch):
    prompts: list[str] = []

    def fake_chat(model, messages, *args, on_text, **_):
        prompts.append(str(messages[-1]["content"]))
        reply = f"{REPLY} ({len(prompts)})"
        on_text(reply)
        return StreamResult(text=reply)

    monkeypatch.setattr("ov.agent.integrations.copilot.stream_chat", fake_chat)
    monkeypatch.setattr("ov.agent.integrations.copilot.supports_vision", lambda _: True)

    from ov.agent.engine.run_manager import runs

    def start(access: str = "ask", prompt: str = "hi"):
        run = runs.create({"access": access, "prompt": prompt, "instance": "acme"}, "copilot", "test-model")
        wait_done(run)
        return run

    return start, prompts


def call(name, args, ctx):
    return tool_named(name).handler(args, ctx)


def test_a_thread_starts_another_thread_with_at_most_its_own_access(agent):
    start, prompts = agent
    here = start("ask")

    result = call("thread_create", {"prompt": "Check rule 100024528", "title": "Rule check"}, here)
    created = db.get_thread(result.split()[2])

    assert created["title"] == "Rule check" and created["instance"] == "acme"
    assert db.thread_access(created["id"]) == "ask"
    wait_for(lambda: any("Check rule 100024528" in p and f"(thread:{here.id})" in p for p in prompts))
    with pytest.raises(ToolError, match="at most ask access"):
        call("thread_create", {"prompt": "x", "access": "full"}, here)


def test_a_thread_organizes_itself_and_others(agent):
    start, _ = agent
    here, other = start(), start()

    renamed = call("thread_update", {"thread": other.id, "title": "Kafka lag", "pinned": True}, here)
    assert "renamed to Kafka lag, pinned" in renamed
    assert db.get_thread(other.id)["pinned"] and db.get_thread(other.id)["title"] == "Kafka lag"

    call("thread_update", {"thread": f"http://127.0.0.1:5180/#/thread/{other.id}", "snooze": "2999-01-01 09:00"}, here)
    assert db.get_thread(other.id)["snoozedUntil"] > db.now_ms()
    call("thread_update", {"thread": other.id, "snooze": "off"}, here)
    assert "snoozedUntil" not in db.get_thread(other.id)

    call("thread_update", {"settled": True}, here)
    assert db.get_thread(here.id)["settled"]

    with pytest.raises(ToolError, match="after now"):
        call("thread_update", {"snooze": "2000-01-01 09:00"}, here)
    with pytest.raises(ToolError, match="local time like"):
        call("thread_update", {"snooze": "tomorrow"}, here)
    with pytest.raises(ToolError, match="Nothing to change"):
        call("thread_update", {}, here)


def test_threads_are_listed_by_scope(agent):
    start, _ = agent
    here, other = start(), start()
    db.set_pinned(other.id, True)

    listed = call("thread_list", {}, here)
    pinned = call("thread_list", {"scope": "pinned"}, here)

    assert f"- {here.id} |" in listed and "this thread" in listed and f"- {other.id} |" in listed
    assert other.id in pinned and here.id not in pinned
    assert call("thread_list", {"scope": "settled"}, here).startswith("No settled threads.")


def test_a_message_to_another_thread_reopens_it_and_its_reply_can_be_awaited(agent):
    start, prompts = agent
    here, other = start(), start()
    db.set_settled(other.id, True)

    call("thread_send", {"thread": other.id, "text": "Now check the import"}, here)
    waited = call("thread_wait", {"thread": other.id, "seconds": 30}, here)

    assert any("Now check the import" in p for p in prompts)
    assert "is done" in waited and f"{REPLY} ({len(prompts)})" in waited
    assert "settled" not in db.get_thread(other.id)
    with pytest.raises(ToolError, match="That is this thread"):
        call("thread_send", {"thread": here.id, "text": "x"}, here)


def test_instructing_a_thread_with_more_access_needs_the_user(agent, monkeypatch):
    start, _ = agent
    reader, writer = start("read"), start("auto")
    monkeypatch.setattr(reader, "ask_approval", lambda question, detail, reason="": Approval(False, ""))

    with pytest.raises(ToolError, match="did not let this thread"):
        call("thread_send", {"thread": writer.id, "text": "delete it"}, reader)


def test_snoozing_a_thread_mid_turn_takes_effect_when_the_turn_ends(agent):
    start, _ = agent
    here = start()
    here.emit({"type": "status", "status": "running"})

    done = call("thread_update", {"snooze": "2999-01-01 09:00"}, here)
    assert "once its turn ends" in done and "snoozedUntil" not in db.get_thread(here.id)

    here.emit({"type": "status", "status": "done"})
    assert db.get_thread(here.id)["snoozedUntil"] > db.now_ms()


def test_waking_a_thread_mid_turn_cancels_the_snooze_it_was_going_to_get(agent):
    start, _ = agent
    here = start()
    here.emit({"type": "status", "status": "running"})
    call("thread_update", {"snooze": "2999-01-01 09:00"}, here)

    call("thread_update", {"snooze": "off"}, here)
    here.emit({"type": "status", "status": "done"})

    assert "snoozedUntil" not in db.get_thread(here.id)


def test_messaging_a_thread_the_user_works_with_in_its_browser_needs_the_user(agent, monkeypatch):
    start, _ = agent
    here, browsing = start(), start()
    browsing.browser._held = True
    monkeypatch.setattr(here, "ask_approval", lambda question, detail, reason="": Approval(False, ""))

    with pytest.raises(ToolError, match="did not let this thread"):
        call("thread_send", {"thread": browsing.id, "text": "make the change through the API"}, here)
    assert browsing.browser.ui_only


def test_while_the_user_works_in_the_browser_other_threads_cannot_make_the_change(agent, monkeypatch):
    start, _ = agent
    here, writer = start("auto"), start("auto")
    here.browser._held = True
    monkeypatch.setattr(here, "ask_approval", lambda question, detail, reason="": Approval(False, ""))

    created = call("thread_create", {"prompt": "Fix rule 1"}, here)

    assert "(read access)" in created
    with pytest.raises(ToolError, match="at most read access"):
        call("thread_create", {"prompt": "Fix rule 1", "access": "auto"}, here)
    with pytest.raises(ToolError, match="did not let this thread"):
        call("thread_send", {"thread": writer.id, "text": "apply the fix"}, here)


@pytest.mark.parametrize("seconds", [0, -5, 9999, "soon", True])
def test_waiting_takes_only_a_sensible_number_of_seconds(agent, seconds):
    start, _ = agent
    here, other = start(), start()

    with pytest.raises(ToolError, match="whole number"):
        call("thread_wait", {"thread": other.id, "seconds": seconds}, here)
