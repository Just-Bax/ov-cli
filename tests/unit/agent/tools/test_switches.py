from __future__ import annotations

import pytest
from helpers.agent import FakeContext

from ov.agent.instances import graph
from ov.agent.tools import plsql, switches, tool_named
from ov.agent.tools.base import ToolError

SWITCHED = "100\t0\t1\tKafka: Process Messages\n200\t1\t0\tKafka: Purge Staging\n"


@pytest.fixture
def executed(logged_in, monkeypatch):
    blocks: list[str] = []
    replies = {"output": SWITCHED}
    monkeypatch.setattr(plsql, "web_session_alive", lambda alias: True)
    monkeypatch.setattr(graph, "_written", set())
    monkeypatch.setattr(plsql, "_execute", lambda alias, block: blocks.append(block) or replies["output"])
    return blocks, replies


def _rule(args, ctx):
    return tool_named("ov_rule").handler(args, ctx)


def test_auto_turns_rules_on_without_asking_and_reports_each_state(executed, tmp_path):
    blocks, _ = executed
    ctx = FakeContext(tmp_path, write=True, auto=True)

    report = _rule({"action": "enable", "ids": [200, 100, 100]}, ctx)

    assert ctx.asked == []
    assert "where rule_id in (100, 200)" in blocks[0] and "set is_enabled = 1" in blocks[0]
    assert report.splitlines() == [
        "Switched 1 of 2 rules on on acme.onevizion.test:",
        "- 100 Kafka: Process Messages: was off, now on",
        "- 200 Kafka: Purge Staging: already on",
    ]


def test_always_ask_waits_for_approval_and_a_rejection_changes_nothing(executed, tmp_path):
    blocks, _ = executed
    ctx = FakeContext(tmp_path, write=True, approve="Reject")

    with pytest.raises(ToolError, match="rejected"):
        tool_named("ov_module").handler({"action": "disable", "ids": [7]}, ctx)
    assert blocks == [] and "update module" in ctx.asked[0]


def test_read_only_threads_cannot_switch_but_can_compile_check(executed, tmp_path):
    blocks, replies = executed
    replies["output"] = "100\tKafka: Process Messages\tcompiles\n300\tWebhook\tnot a PL/SQL rule\n"
    ctx = FakeContext(tmp_path)

    with pytest.raises(ToolError, match="Read-only"):
        _rule({"action": "disable", "ids": [100]}, ctx)

    report = _rule({"action": "check", "ids": [100, 300]}, ctx)
    assert "nothing changed" in report and "- 300 Webhook: not a PL/SQL rule" in report
    assert len(blocks) == 1 and "pkg_sql_validate.plsql_block" in blocks[0] and "update" not in blocks[0]


def test_modules_only_switch_on_or_off(executed, tmp_path):
    with pytest.raises(ToolError, match="enable or disable"):
        tool_named("ov_module").handler({"action": "check", "ids": [7]}, FakeContext(tmp_path, write=True, full=True))


@pytest.mark.parametrize("ids", [[], [0], list(range(1, switches.MAX_IDS + 2))])
def test_ids_are_bounded(executed, tmp_path, ids):
    with pytest.raises(ToolError, match="positive ids"):
        _rule({"action": "enable", "ids": ids}, FakeContext(tmp_path, write=True, auto=True))


def test_output_it_cannot_read_is_reported_not_guessed(executed, tmp_path):
    _, replies = executed
    replies["output"] = "Rules enabled: 1"

    with pytest.raises(ToolError, match="unexpected"):
        _rule({"action": "enable", "ids": [100]}, FakeContext(tmp_path, write=True, auto=True))
