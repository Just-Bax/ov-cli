from __future__ import annotations

import json

import pytest
from helpers.sessions import seed_session

from ov.agent.engine import prompt
from ov.agent.instances import forget, grouping, groups
from ov.agent.instances.ovproc import instances
from ov.onevizion import session as session_store

LUMEN = {
    "lumen": "https://lumen.onevizion.test",
    "dev-lumen": "https://dev-lumen.onevizion.test",
    "test2-lumen": "https://test2-lumen.onevizion.test",
    "apps2": "https://apps2.onevizion.test",
}
PLACED = {
    "lumen": ("Lumen", "production", None),
    "dev-lumen": ("Lumen", "development", None),
    "test2-lumen": ("Lumen", "test", 2),
    "apps2": ("Internal", None, None),
}


@pytest.fixture
def lumen(ov_home):
    for alias, url in LUMEN.items():
        seed_session(url, alias=alias)
    return ov_home


@pytest.fixture
def model(monkeypatch):
    asked: list[dict] = []

    def ask(body: str) -> tuple[str, str]:
        request = json.loads(body)
        asked.append(request)
        rows = [
            dict(zip(("group", "environment", "number"), PLACED[i["alias"]], strict=True), alias=i["alias"])
            for i in request["instances"]
        ]
        return f"Sure: {json.dumps({'instances': rows})}", "fast"

    monkeypatch.setattr(grouping, "_ask", ask)
    return asked


def _by_alias() -> dict[str, dict]:
    return {row["alias"]: row for row in instances()}


def test_regroup_places_every_instance_with_its_environment(lumen, model):
    grouping.regroup()

    rows = _by_alias()
    assert rows["test2-lumen"]["group"] == {"id": "lumen", "name": "Lumen"}
    assert (rows["test2-lumen"]["environment"], rows["test2-lumen"]["environmentNumber"]) == ("test", 2)
    assert rows["apps2"]["group"]["name"] == "Internal"
    assert rows["apps2"]["environment"] is None
    assert not rows["lumen"]["grouping"]["manual"]


def test_a_new_sign_in_is_placed_with_the_groups_that_exist(lumen, model, monkeypatch):
    grouping.regroup()
    seed_session("https://sandbox-lumen.onevizion.test", alias="sandbox-lumen")
    monkeypatch.setitem(PLACED, "sandbox-lumen", ("Lumen", "sandbox", None))

    grouping.place(["sandbox-lumen"])

    assert [i["alias"] for i in model[-1]["instances"]] == ["sandbox-lumen"]
    assert {g["name"] for g in model[-1]["groups"]} == {"Lumen", "Internal"}
    assert _by_alias()["sandbox-lumen"]["group"]["id"] == "lumen"


def test_manual_changes_survive_a_regroup(lumen, model):
    grouping.regroup()
    groups.set_manual("apps2", "Demo", None, None)
    groups.set_manual("dev-lumen", None, "development", None)

    grouping.regroup()

    rows = _by_alias()
    assert rows["apps2"]["group"]["name"] == "Demo"
    assert rows["dev-lumen"]["group"] is None
    assert "apps2" not in [i["alias"] for i in model[-1]["instances"]]
    assert {g["name"]: len(g["instances"]) for g in model[-1]["groups"]} == {"Lumen": 0, "Demo": 1}


def test_a_renamed_group_keeps_its_id_and_merges_into_a_same_named_one(lumen, model):
    grouping.regroup()

    groups.rename("lumen", "Lumen Corp")
    assert _by_alias()["lumen"]["group"] == {"id": "lumen", "name": "Lumen Corp"}

    groups.rename("lumen", "internal")
    assert {row["group"]["id"] for row in instances()} == {"internal"}


def test_ungroup_pins_every_member_outside_any_group(lumen, model):
    grouping.regroup()

    groups.ungroup("lumen")

    rows = _by_alias()
    assert rows["lumen"]["group"] is None and rows["lumen"]["grouping"]["manual"]
    assert "lumen" not in groups.load()["groups"]


def test_a_reply_that_skips_an_instance_is_an_error_shown_on_it(lumen, monkeypatch):
    monkeypatch.setattr(grouping, "_ask", lambda body: ('{"instances": []}', "fast"))

    with pytest.raises(grouping.GroupingError, match="did not place"):
        grouping.place(["lumen"])

    assert _by_alias()["lumen"]["grouping"] == {
        "placed": False,
        "manual": False,
        "placing": False,
        "error": "fast did not place lumen.",
    }


@pytest.mark.parametrize(
    ("environment", "number", "message"),
    [("staging", None, "Unknown environment"), ("test", 0, "whole number"), (None, 2, "needs an environment")],
)
def test_bad_environments_are_refused(lumen, environment, number, message):
    with pytest.raises(groups.GroupError, match=message):
        groups.set_manual("lumen", "Lumen", environment, number)


def test_production_drops_a_number_and_labels_read_well():
    assert groups.environment_of("production", 3) == ("production", None)
    assert groups.environment_label("sandbox", 2) == "Sandbox 2"
    assert groups.environment_label(None, None) == ""


def test_the_prompt_lists_instances_by_group_in_environment_order(lumen, model):
    grouping.regroup()

    listed = prompt._instance_list(instances())

    lumen_section = listed.split("Lumen:\n")[1].split("\nInternal:")[0]
    assert [line.split(" ")[1] for line in lumen_section.splitlines()] == ["lumen", "dev-lumen", "test2-lumen"]
    assert "- test2-lumen [Test 2]: https://test2-lumen.onevizion.test" in listed


def test_forgetting_and_pruning_drop_placements(lumen, model):
    grouping.regroup()

    forget.forget("apps2", LUMEN["apps2"])
    assert "apps2" not in groups.load()["members"]

    session_store.remove("dev-lumen")
    forget.prune()
    assert set(groups.load()["members"]) == {"lumen", "test2-lumen"}
