from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from ov.core.paths import agent_dir, slugify, write_atomic

ENVIRONMENTS = ("production", "development", "test", "sandbox")
NUMBERED = frozenset({"development", "test", "sandbox"})
GROUP_NAME_CHARS = 40
GROUPS_FILE = "instance_groups.json"

_lock = threading.RLock()
_placing: set[str] = set()
_errors: dict[str, str] = {}


class GroupError(ValueError):
    pass


def _file() -> Path:
    return agent_dir() / GROUPS_FILE


def load() -> dict[str, Any]:
    path = _file()
    if not path.is_file():
        return {"groups": {}, "members": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def _save(data: dict[str, Any]) -> None:
    used = {member["group"] for member in data["members"].values() if member["group"]}
    data["groups"] = {gid: name for gid, name in data["groups"].items() if gid in used}
    write_atomic(_file(), json.dumps(data, indent=2))


def clean_name(name: Any) -> str:
    cleaned = " ".join(str(name or "").split())
    if not cleaned:
        raise GroupError("A group needs a name.")
    if len(cleaned) > GROUP_NAME_CHARS:
        raise GroupError(f"A group name has at most {GROUP_NAME_CHARS} characters.")
    return cleaned


def _group_id(groups: dict[str, str], name: Any) -> str:
    cleaned = clean_name(name)
    same = next((gid for gid, known in groups.items() if known.casefold() == cleaned.casefold()), None)
    if same is not None:
        return same

    gid = slugify(cleaned)
    groups.setdefault(gid, cleaned)
    return gid


def environment_of(environment: Any, number: Any) -> tuple[str | None, int | None]:
    if environment is None:
        if number is not None:
            raise GroupError("An environment number needs an environment.")
        return None, None

    if environment not in ENVIRONMENTS:
        raise GroupError(f"Unknown environment {environment!r}. Use one of: {', '.join(ENVIRONMENTS)}.")
    if number is None or environment not in NUMBERED:
        return environment, None

    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise GroupError(f"An environment number is a whole number from 1, got {number!r}.")
    return environment, number


def environment_label(environment: str | None, number: int | None) -> str:
    if environment is None:
        return ""
    return f"{environment.capitalize()} {number}" if number else environment.capitalize()


def order(environment: str | None, number: int | None) -> tuple[int, int]:
    rank = ENVIRONMENTS.index(environment) if environment else len(ENVIRONMENTS)
    return rank, number or 0


def _member(data: dict[str, Any], group: Any, environment: Any, number: Any, manual: bool) -> dict[str, Any]:
    env, num = environment_of(environment, number)
    gid = _group_id(data["groups"], group) if group else None
    return {"group": gid, "environment": env, "number": num, "manual": manual}


def save_placements(placements: list[dict[str, Any]]) -> None:
    with _lock:
        data = load()
        for placement in placements:
            current = data["members"].get(placement["alias"])
            if current and current["manual"]:
                continue
            data["members"][placement["alias"]] = _member(
                data, placement["group"], placement["environment"], placement["number"], False
            )

        _save(data)


def set_manual(alias: str, group: Any, environment: Any, number: Any) -> None:
    with _lock:
        data = load()
        data["members"][alias] = _member(data, group, environment, number, True)
        _save(data)


def rename(group_id: str, name: Any) -> None:
    with _lock:
        data = load()
        if group_id not in data["groups"]:
            raise GroupError(f"No group {group_id!r}.")

        cleaned = clean_name(name)
        target = next(
            (
                gid
                for gid, known in data["groups"].items()
                if gid != group_id and known.casefold() == cleaned.casefold()
            ),
            None,
        )
        if target is None:
            data["groups"][group_id] = cleaned
        else:
            for member in data["members"].values():
                if member["group"] == group_id:
                    member["group"] = target

        _save(data)


def ungroup(group_id: str) -> None:
    with _lock:
        data = load()
        if group_id not in data["groups"]:
            raise GroupError(f"No group {group_id!r}.")

        for member in data["members"].values():
            if member["group"] == group_id:
                member.update(group=None, manual=True)

        _save(data)


def reset(alias: str) -> None:
    with _lock:
        data = load()
        data["members"].pop(alias, None)
        _save(data)


def forget(alias: str) -> None:
    reset(alias)
    with _lock:
        _errors.pop(alias, None)


def prune(known: set[str]) -> None:
    with _lock:
        data = load()
        data["members"] = {alias: member for alias, member in data["members"].items() if alias in known}
        _save(data)


def mark_placing(aliases: list[str]) -> None:
    with _lock:
        _placing.update(aliases)
        for alias in aliases:
            _errors.pop(alias, None)


def done_placing(aliases: list[str], error: str | None) -> None:
    with _lock:
        _placing.difference_update(aliases)
        if error:
            _errors.update(dict.fromkeys(aliases, error))


def is_placing(alias: str) -> bool:
    with _lock:
        return alias in _placing


def fields(data: dict[str, Any], alias: str) -> dict[str, Any]:
    member = data["members"].get(alias)
    gid = member["group"] if member else None
    with _lock:
        placing, error = alias in _placing, _errors.get(alias)

    return {
        "group": {"id": gid, "name": data["groups"][gid]} if gid else None,
        "environment": member["environment"] if member else None,
        "environmentNumber": member["number"] if member else None,
        "grouping": {
            "placed": member is not None,
            "manual": bool(member and member["manual"]),
            "placing": placing,
            **({"error": error} if error else {}),
        },
    }
