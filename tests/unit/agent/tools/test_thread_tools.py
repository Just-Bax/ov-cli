from __future__ import annotations

import pytest
from helpers.agent import FakeContext


def test_finish_keeps_existing_matches_and_the_reply(tmp_path):
    from ov.agent.tools import TOOLS_BY_NAME

    ctx = FakeContext(tmp_path)
    outcomes = []
    ctx.finish = outcomes.append
    TOOLS_BY_NAME["run_report"].handler(
        {
            "findings": [{"title": "t", "verdict": "fix", "summary": "s", "evidence": ["e"]}],
            "existing": [{"key": "IT-1", "title": "x", "covers": "partly"}],
            "reply": "Yes, fixed.",
            "time_saved_minutes": 30,
            "time_saved_basis": "b",
        },
        ctx,
    )

    assert outcomes[0]["existing"] == [{"key": "IT-1", "title": "x", "covers": "partly"}]
    assert outcomes[0]["reply"] == "Yes, fixed."


def test_a_report_takes_only_known_verdicts_and_coverage(tmp_path):
    from ov.agent.tools import TOOLS_BY_NAME
    from ov.agent.tools.base import ToolError

    report = TOOLS_BY_NAME["run_report"].handler
    finding = {"title": "t", "verdict": "fix", "summary": "s", "evidence": ["e"]}
    with pytest.raises(ToolError, match="verdict, one of"):
        report({"findings": [{**finding, "verdict": "maybe"}]}, FakeContext(tmp_path))
    with pytest.raises(ToolError, match="covers set to one of"):
        report(
            {"findings": [finding], "existing": [{"key": "IT-1", "title": "x", "covers": "kind of"}]},
            FakeContext(tmp_path),
        )


def test_a_change_card_takes_only_known_object_types(tmp_path):
    from ov.agent.tools import tool_named
    from ov.agent.tools.base import ToolError

    ctx = FakeContext(tmp_path)
    card = {"title": "Key by source task", "language": "plsql", "what": "w", "why": "y", "how": "h", "after": "x"}
    with pytest.raises(ToolError, match="entity_type must be one of"):
        tool_named("ov_propose").handler({**card, "entity_type": "DB package (PKG_KAFKA body, WORKMATE)"}, ctx)
    tool_named("ov_propose").handler({**card, "entity_type": "DB Package", "entity_id": "12414"}, ctx)
    shown = ctx.events[-1]["change"]
    assert shown["entityType"] == "db package" and shown["link"].endswith("/admin/dbpackage/Form.do?id=12414")


def test_run_read_finds_lines_with_context_and_reads_the_end(tmp_path):
    from ov.agent.tools import tool_named
    from ov.agent.tools.base import ToolError

    lines = [f"line {n}" for n in range(1, 21)]
    lines[4], lines[6], lines[17] = "RULE_ID 5", "RULE_ID 7", "rule_id 18"
    (tmp_path / "export.xml").write_text("\n".join(lines), encoding="utf-8")
    read = tool_named("run_read").handler
    ctx = FakeContext(tmp_path)

    found = read({"path": "export.xml", "pattern": "rule_id", "context": 1}, ctx)
    assert found.splitlines() == [
        "3 matching lines of 20:",
        "4: line 4",
        "5: RULE_ID 5",
        "6: line 6",
        "7: RULE_ID 7",
        "8: line 8",
        "--",
        "17: line 17",
        "18: rule_id 18",
        "19: line 19",
    ]
    assert read({"path": "export.xml", "tail": 2}, ctx) == "19: line 19\n20: line 20"
    assert read({"path": "export.xml", "pattern": "nothing"}, ctx) == "No line matches 'nothing' (20 lines)."
    with pytest.raises(ToolError, match="not a valid regular expression"):
        read({"path": "export.xml", "pattern": "("}, ctx)
