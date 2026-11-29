"""AUDIO stage (studio/production/sound_stage.py): the sound plan's beds run edge to edge (no silent gap), follow each scene's sfxQuery, pick the
studio's CC0 library by keyword, put a cue on every shot with a visible event; stored for the edit. The mix itself:
workers/tests/test_sound_plan_mix.py."""

import json
import uuid

from studio.production.sound_stage import SoundStage, best, build, load_library
from studio.tests.pworld import make_deps, seed_video

LIB = {"beds": [{"file": "night.mp3", "keywords": ["night", "insects"], "credit": "night CC0"},
                {"file": "rain.mp3", "keywords": ["rain", "drop", "water"], "credit": "rain CC0"}],
       "cues": [{"file": "thump.mp3", "keywords": ["step", "fall", "drop"], "credit": "thump CC0"},
                {"file": "rain.mp3", "keywords": ["rain", "splash", "water"], "credit": "rain CC0"}]}
EVENT = {"subject": "the dog", "action": "splashes into the water", "startState": "dry", "endState": "wet"}


def _shot(n, scene, start, dur=5.0, q=None, event=None):
    return {"n": n, "scene": scene, "startSec": start, "durationSec": dur, "sfxQuery": q, "event": event}


def test_beds_cover_the_whole_video_edge_to_edge_and_follow_the_scenes():
    shots = [_shot(1, "a", 0, q=None), _shot(2, "b", 5, q="Night insects"), _shot(3, "b", 10), _shot(4, "c", 15, q=None),
             _shot(5, "d", 20, q="heavy rain"), _shot(6, "d", 25, dur=4.5)]
    sp = build(shots, LIB)
    beds = sp["beds"]
    assert sp["totalSec"] == 29.5
    assert [(b["query"], b["startSec"], b["endSec"]) for b in beds] == [("night insects", 0.0, 20.0), ("heavy rain", 20.0, 29.5)], \
        "scene a takes the first query, scene c keeps the one before: no gap"
    assert beds[0]["file"] == "night.mp3" and beds[1]["file"] == "rain.mp3" and beds[1]["source"] == "library"


def test_an_unknown_query_goes_to_freesound_and_no_query_at_all_is_a_procedural_bed():
    assert build([_shot(1, "a", 0, q="city traffic")], LIB)["beds"][0] | {} == {
        "query": "city traffic", "startSec": 0.0, "endSec": 5.0, "source": "freesound", "file": None, "credit": None}
    bed = build([_shot(1, "a", 0), _shot(2, "b", 5)], LIB)["beds"]
    assert len(bed) == 1 and bed[0]["source"] == "procedural" and (bed[0]["startSec"], bed[0]["endSec"]) == (0.0, 10.0)


def test_a_cue_lands_on_every_shot_with_a_visible_event():
    sp = build([_shot(1, "a", 0, q="rain"), _shot(2, "a", 5, event=EVENT), _shot(3, "a", 10, event={**EVENT, "action": "jumps"})], LIB)
    assert [(c["shot"], c["atSec"], c["file"]) for c in sp["cues"]] == [(2, 7.0, "rain.mp3"), (3, 12.0, "thump.mp3")]
    assert build([_shot(1, "a", 0, event={"action": "waves"})], LIB)["cues"][0]["file"] == "thump.mp3", "no keyword: the default cue"
    assert build([_shot(1, "a", 0, event=EVENT)], {"beds": [], "cues": []})["cues"] == [], "no cue sounds: no cues"


def test_keyword_match_handles_plurals_and_ties():
    assert best(LIB["beds"], "Rain drops on a roof")["file"] == "rain.mp3"
    assert best(LIB["beds"], "a quiet office") is None


def test_the_library_config_only_lists_files_that_exist(tmp_path):
    (tmp_path / "a.mp3").write_bytes(b"x")
    cfg = tmp_path / "lib.yaml"
    cfg.write_text(f"root: '{tmp_path}'\nsounds:\n  - {{file: a.mp3, use: [bed, cue], keywords: [Wind], credit: c}}\n"
                   "  - {file: missing.mp3, use: bed, keywords: [x]}\n", encoding="utf-8")
    lib = load_library(cfg)
    assert [e["keywords"] for e in lib["beds"]] == [["wind"]] and len(lib["cues"]) == 1
    assert load_library(tmp_path / "none.yaml") == {"beds": [], "cues": []}


def test_the_stage_stores_the_plan_and_the_edit_request_carries_it(scratch_db, tmp_path):
    db = scratch_db
    video = seed_video(db, status="RUNNING")
    deps = make_deps(db)
    scene = uuid.uuid4()
    db.execute("INSERT INTO scene (id, video_id, ord, title) VALUES (%(s)s, %(v)s, 0, 'S')", {"s": scene, "v": video})
    for i, p in enumerate(({"sfxQuery": "night insects"}, {"visibleEvent": EVENT})):
        db.execute("INSERT INTO shot (id, scene_id, ord, duration_target_sec, description, prompt_json) VALUES (%(id)s, %(sc)s, %(o)s, 5, 'x', "
                   "CAST(%(p)s AS jsonb))", {"id": uuid.uuid4(), "sc": scene, "o": i, "p": json.dumps(p)})
    stage = SoundStage(deps, tmp_path / "no-library.yaml", elevenlabs_sfx=True)
    r = stage.plan(video, "softer rain")
    assert "1 ambience bed covering the whole 10 s" in r.summary and "-14 LUFS" in r.summary and "nothing was spent" in r.summary
    sp = stage.sound_plan(video)
    assert sp["beds"][0]["source"] == "freesound" and sp["cues"] == [] and sp["ownerNotes"] == "softer rain"
    assert json.loads(r.artifact_json)["totalSec"] == 10.0
    assert "plan" in json.loads(db.rows("SELECT plan_json::text AS p FROM video WHERE id = %(v)s", {"v": video})[0]["p"]), "the plan itself is kept"
    rows = db.rows("SELECT plan_json -> 'soundPlan' AS sp FROM video WHERE id = %(v)s", {"v": video})
    assert rows[0]["sp"]["totalSec"] == 10.0


def test_a_plan_file_beat_carries_its_ambience_query_to_the_shot():
    from studio.config import REPO_ROOT
    from studio.planner import imported

    doc = json.loads((REPO_ROOT / "docs/shorts/moon-10x-closer-plan.json").read_text(encoding="utf-8"))
    doc["scenes"][0]["beats"][0]["sfxQuery"] = " night city rain "
    assert imported.parse(doc).shot_plan().shots[0].sfxQuery == "night city rain"
