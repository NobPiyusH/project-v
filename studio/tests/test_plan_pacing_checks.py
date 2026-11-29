"""Plan checks from the ant-film post-mortem (25 Nov 2026): look-alike pictures, prompts that ask for no change, and long stretches
with no visible event. All are warnings shown before any money is spent."""
from studio.agents.types import VisibleEvent
from studio.planner import imported
from studio.planner.imported import ImportedBeat


def ev():
    return VisibleEvent.model_validate({"subject": "a drop", "action": "falls", "startState": "above the water", "endState": "splashed"})


def beat(prompt, start, dur=3.0, event=True):
    return ImportedBeat(prompt=prompt, startSec=start, durationSec=dur, visibleEvent=ev() if event else None)


def test_lookalike_prompts_are_flagged_and_different_ones_are_not():
    same = [beat("Moonlit meadow with dew on grass blades and dark soil", 0), beat("Dark soil and dew on grass blades in a moonlit meadow", 3)]
    assert imported.lookalike_warnings(same)
    diff = [beat("Moonlit meadow with dew on grass blades", 0), beat("A city street at dusk, people looking up at a bright arch", 3)]
    assert imported.lookalike_warnings(diff) == []


def test_static_wording_is_flagged():
    w = imported.static_wording_warnings([beat("Same scene continuing: the grass barely moves", 0), beat("A rock shatters on impact", 3)])
    assert len(w) == 1 and w[0].startswith("Beat 1")


def test_event_gaps_and_hook():
    assert imported.event_gap_warnings([beat("a", 0), beat("b", 3), beat("c", 6)]) == []
    quiet = [beat("a", 0, 5, event=False), beat("b", 5, 5, event=False), beat("c", 10, 5)]
    w = imported.event_gap_warnings(quiet)
    assert any("first 3 s" in x for x in w) and any("10 s" in x for x in w)


def test_no_events_at_all_is_one_long_gap():
    w = imported.event_gap_warnings([beat("a", 0, 30, event=False), beat("b", 30, 30, event=False)])
    assert any("60 s" in x for x in w)


def test_the_failed_ant_plan_is_flagged_and_earth_rings_is_clean():
    ant = imported.validate_doc(imported.read_plan_file("ant-hears-at-night-plan.json"))["warnings"]
    assert any("almost no change" in w for w in ant) and any("No visible event" in w for w in ant)
    rings = imported.validate_doc(imported.read_plan_file("earth-rings-plan.json"))["warnings"]
    assert not any(("almost no change" in w) or ("nearly the same" in w) or ("No visible event" in w) for w in rings)
