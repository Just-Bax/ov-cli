from __future__ import annotations

from typing import Any

from ov.agent.tools import (
    browser,
    data_change,
    datadog,
    ddl,
    grid,
    mcp,
    memory,
    onevizion,
    pagerduty,
    plsql,
    switches,
    thread,
    threads,
    workspace,
)
from ov.agent.tools.base import Tool

CORE_TOOLS = [
    *onevizion.TOOLS,
    *switches.TOOLS,
    *data_change.TOOLS,
    *grid.TOOLS,
    *thread.TOOLS,
    *threads.TOOLS,
    *memory.TOOLS,
]
TOOLS = [
    *CORE_TOOLS,
    *plsql.TOOLS,
    *mcp.TOOLS,
    *ddl.TOOLS,
    *browser.MAIN,
    *workspace.TOOLS,
    *datadog.TOOLS,
    *pagerduty.READ_TOOLS,
    *pagerduty.WRITE_TOOLS,
]
TOOLS_BY_NAME = {t.name: t for t in [*TOOLS, *browser.HANDS]}


def _names(tools: list[Tool]) -> list[str]:
    return [t.name for t in tools]


TOOL_GROUPS: list[tuple[str, str, list[str]]] = [
    (
        "OV CLI",
        "signed-in OneVizion instances",
        [
            "ov",
            "ov_sql",
            "ov_export",
            "ov_import",
            "ov_search",
            "ov_map",
            "ov_update",
            "ov_rule",
            "ov_module",
            "ov_plsql",
            "ov_mcp",
            "ov_ddl",
            "ov_case",
            "ov_propose",
        ],
    ),
    (
        "Browser",
        "the OneVizion web UI in a live browser the user watches: snapshot, then mouse and keyboard like a person",
        _names(browser.MAIN),
    ),
    ("Workspace", "the user's code folder: files, search, edits and commands", _names(workspace.TOOLS)),
    ("Datadog", "logs, metrics, monitors, events and APM", _names(datadog.TOOLS)),
    (
        "PagerDuty",
        "incidents and on-call; changes only while allowed",
        _names([*pagerduty.READ_TOOLS, *pagerduty.WRITE_TOOLS]),
    ),
    ("Skills", "guides for each area", ["skill_read"]),
    ("Memory", "facts and corrections kept across threads", _names(memory.TOOLS)),
    (
        "Threads",
        "other OV Agent threads: find and read them, start and message them, rename, pin, snooze, settle, stop "
        "and wait for them; organize threads only when the user asks",
        _names(threads.TOOLS),
    ),
    (
        "Run",
        "the run folder, waiting, questions to the user and the result",
        ["run_read", "run_grid", "run_wait", "run_ask", "run_report"],
    ),
]


def tool_specs(write: bool = False) -> list[dict[str, Any]]:
    offered = [
        *CORE_TOOLS,
        *plsql.offered(),
        *mcp.offered(),
        *ddl.offered(),
        *browser.MAIN,
        *pagerduty.offered_writers(write),
        *workspace.offered(),
        *datadog.offered(),
        *pagerduty.offered_readers(),
    ]
    return [t.spec for t in offered]


def callable_names(write: bool) -> set[str]:
    return {spec["function"]["name"] for spec in tool_specs(write)} | set(_names(browser.HANDS))


def tool_named(name: str) -> Tool | None:
    return TOOLS_BY_NAME.get(name)
