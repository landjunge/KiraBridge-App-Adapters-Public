from pathlib import Path

import pytest

from kirabridge_app_adapters.capabilities import (
    group_of,
    load,
    markdown,
    may_fall_back,
    plan,
)

DATA = load()


def test_every_operation_and_framework_is_placed():
    assert len(DATA["operations"]) == 119
    assert len(DATA["frameworks"]) == 55
    for entry in DATA["frameworks"].values():
        assert entry["capability"] is None or (
            entry["capability"] in DATA["capabilities"]
            or entry["capability"] in DATA["operations"].values())


@pytest.mark.parametrize("capability", sorted(DATA["capabilities"]))
def test_candidates_are_never_chosen_and_fallbacks_share_the_contract(capability):
    for platform in ("darwin", "win32"):
        chosen = plan(capability, platform)
        used = [r for r in [chosen["preferred"], *chosen["fallbacks"]] if r]
        assert all(r["state"] in ("existing", "verified") for r in used)
        if chosen["fallbacks"]:
            assert all(r["same_contract"] for r in used)


def test_only_copying_has_an_automatic_fallback_today():
    with_fallback = {c for c in DATA["capabilities"] if plan(c, "darwin")["fallbacks"]}
    assert with_fallback == {"file.copy", "directory.copy"}


def test_fallback_only_when_nothing_can_have_happened():
    assert may_fall_back("unavailable")
    assert not any(map(may_fall_back, ("unknown", "failed", "rejected", "ok")))


def test_document_matches_the_data():
    text = (Path(__file__).parents[1] / "docs/CAPABILITIES.md").read_text(encoding="utf-8")
    assert text == markdown()


@pytest.mark.parametrize(("app", "capability", "group"), [
    ("com.apple.Notes", "note.get.name", "note.read"),
    ("com.apple.Notes", "folder.exists", "note.read"),
    ("com.apple.Notes", "note.set.body", "note.write"),
    ("com.apple.reminders", "list.make", "reminder.manage"),
    ("com.apple.finder", "file.move", None),
])
def test_groups_are_derived_from_the_card_capability(app, capability, group):
    assert group_of(app, capability) == group
    assert group is None or group in DATA["capabilities"]
