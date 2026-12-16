from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ov.agent.tools.base import (
    UI_ONLY,
    Tool,
    ToolContext,
    ToolError,
    brief,
    fixed_action_approved,
)
from ov.agent.tools.onevizion import INSTANCE
from ov.agent.tools.plsql import run_block, signed_in_for

MAX_IDS = 20
FIELD_SEPARATOR = "\t"
ENABLE = "enable"
DISABLE = "disable"
CHECK = "check"
STATE_WORDS = {"0": "off", "1": "on"}
BLOCKED = (
    "Blocked: this thread is Read-only, so nothing was switched. Do not retry. Tell the user they can switch the "
    "thread to Always ask or Auto below the chat if they want it done."
)
REJECTED = "The user rejected this. Do not retry it; ask what they want instead."
UNEXPECTED_OUTPUT = "The {label} block printed something unexpected, so check the result with ov_sql:\n{output}"


@dataclass(frozen=True)
class Target:
    label: str
    table: str
    id_column: str
    name_column: str


RULE = Target("rule", "rule", "rule_id", "rule")
MODULE = Target("module", "module", "module_id", "module_name")


def _ids(args: dict[str, Any]) -> list[int]:
    try:
        ids = sorted({int(str(value).strip()) for value in args.get("ids") or []})
    except ValueError:
        raise ToolError("ids must be whole numbers.") from None

    if not ids or len(ids) > MAX_IDS or min(ids) <= 0:
        raise ToolError(f"Give 1 to {MAX_IDS} positive ids.")
    return ids


def _found_check(target: Target, ids: list[int]) -> str:
    listed = ", ".join(map(str, ids))
    return f"""    select count(*)
      into v_found
      from {target.table}
     where {target.id_column} in ({listed});

    if v_found <> {len(ids)} then
        raise_application_error(-20000, 'Found ' || v_found || ' of the {len(ids)} {target.label} ids.');
    end if;
"""


def switch_block(target: Target, ids: list[int], enabled: int) -> str:
    listed = ", ".join(map(str, ids))
    return f"""declare
    v_found number;
begin
{_found_check(target, ids)}
    for rec in (
        select {target.id_column} as id,
               {target.name_column} as name,
               is_enabled
          from {target.table}
         where {target.id_column} in ({listed})
         order by {target.id_column}
    ) loop
        update {target.table}
           set is_enabled = {enabled}
         where {target.id_column} = rec.id
           and is_enabled <> {enabled};

        dbms_output.put_line(rec.id || chr(9) || rec.is_enabled || chr(9) || sql%rowcount || chr(9) || rec.name);
    end loop;
end;"""


def compile_block(ids: list[int]) -> str:
    listed = ", ".join(map(str, ids))
    return f"""declare
    v_found number;
    v_code clob;
begin
{_found_check(RULE, ids)}
    for rec in (
        select rule_id,
               rule,
               rule_class_id,
               sql_text
          from rule
         where rule_id in ({listed})
         order by rule_id
    ) loop
        if rec.rule_class_id = pkg_ruleator.c_class_plsql then
            begin
                v_code := rec.sql_text;
                pkg_sql_validate.plsql_block(v_code);
                dbms_output.put_line(rec.rule_id || chr(9) || rec.rule || chr(9) || 'compiles');
            exception
                when others then
                    dbms_output.put_line(rec.rule_id || chr(9) || rec.rule || chr(9) || replace(sqlerrm, chr(10), ' '));
            end;
        else
            dbms_output.put_line(rec.rule_id || chr(9) || rec.rule || chr(9) || 'not a PL/SQL rule');
        end if;
    end loop;
end;"""


def _rows(output: str, fields: int, label: str) -> list[list[str]]:
    rows = [line.split(FIELD_SEPARATOR, fields - 1) for line in output.strip().splitlines() if line.strip()]
    if not rows or any(len(row) != fields for row in rows):
        raise ToolError(UNEXPECTED_OUTPUT.format(label=label, output=output))
    return rows


def _switch_report(target: Target, action: str, host: str, output: str) -> str:
    rows = _rows(output, 4, target.label)
    wanted = "on" if action == ENABLE else "off"
    changed = sum(1 for _, _, count, _ in rows if count != "0")
    lines = [
        f"- {ident} {name}: "
        + (f"was {STATE_WORDS.get(before, before)}, now {wanted}" if count != "0" else f"already {wanted}")
        for ident, before, count, name in rows
    ]
    return f"Switched {changed} of {len(rows)} {target.label}s {wanted} on {host}:\n" + "\n".join(lines)


def _switch(target: Target, args: dict[str, Any], ctx: ToolContext) -> str:
    action = str(args.get("action") or "")
    if action not in (ENABLE, DISABLE):
        raise ToolError(f"action must be {ENABLE} or {DISABLE}.")

    ids = _ids(args)
    if not ctx.can_write():
        raise ToolError(BLOCKED)

    if ctx.browser.ui_only:
        raise ToolError(UI_ONLY)

    signed_in = signed_in_for(args.get("instance"), ctx)
    block = switch_block(target, ids, 1 if action == ENABLE else 0)
    question = (
        f"Turn {'on' if action == ENABLE else 'off'} {target.label}s {', '.join(map(str, ids))} on {signed_in[1]}?"
    )
    if not fixed_action_approved(ctx, question, block):
        raise ToolError(REJECTED)

    return _switch_report(target, action, signed_in[1], run_block(signed_in, block, writes=True))


def _compile(args: dict[str, Any], ctx: ToolContext) -> str:
    ids = _ids(args)
    signed_in = signed_in_for(args.get("instance"), ctx)
    rows = _rows(run_block(signed_in, compile_block(ids), writes=False), 3, RULE.label)
    lines = [f"- {ident} {name}: {result}" for ident, name, result in rows]
    return f"Compile check on {signed_in[1]}, nothing changed:\n" + "\n".join(lines)


def _rule(args: dict[str, Any], ctx: ToolContext) -> str:
    if args.get("action") == CHECK:
        return _compile(args, ctx)
    return _switch(RULE, args, ctx)


def _module(args: dict[str, Any], ctx: ToolContext) -> str:
    return _switch(MODULE, args, ctx)


def _label(target: Target) -> Any:
    return lambda a: brief(
        f"{a.get('action', '')} {target.label} {', '.join(map(str, a.get('ids') or []))}"
        f"{' @ ' + a['instance'] if a.get('instance') else ''}"
    )


IDS = {"type": "array", "items": {"type": "integer"}, "description": f"The ids, up to {MAX_IDS}"}

TOOLS = [
    Tool(
        "ov_rule",
        "Turn rules on or off, or compile-check their PL/SQL, on a OneVizion instance. A fixed, safe action: it "
        "checks that every id exists before changing anything, changes only rules not already in that state, and "
        "reports each rule's state before and after. enable and disable change the instance, so they need changes "
        "allowed; in Auto and Full access they run without asking, in Always ask the user approves them. check only "
        "compiles each rule's code without running it and changes nothing. Use it instead of ov_plsql for these, for "
        "example to turn back on the rules an import switched off.",
        {
            "instance": INSTANCE,
            "action": {"type": "string", "enum": [ENABLE, DISABLE, CHECK]},
            "ids": IDS,
        },
        ["action", "ids"],
        _label(RULE),
        _rule,
        background=False,
    ),
    Tool(
        "ov_module",
        "Turn Vizion Hub modules on or off on a OneVizion instance. A fixed, safe action: it checks that every id "
        "exists before changing anything, changes only modules not already in that state, and reports each module's "
        "state before and after. It changes the instance, so it needs changes allowed; in Auto and Full access it "
        "runs without asking, in Always ask the user approves it.",
        {
            "instance": INSTANCE,
            "action": {"type": "string", "enum": [ENABLE, DISABLE]},
            "ids": IDS,
        },
        ["action", "ids"],
        _label(MODULE),
        _module,
        background=False,
    ),
]
