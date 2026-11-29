"""AUDIO stage: the video's sound plan (owner's sound-mix task, 29 Nov 2026). Free: control-plane work only, no paid call.

What it decides, for the edit (ASSEMBLY) to mix:
- an ambience bed per scene from its shots' `sfxQuery`. A scene without one keeps the bed before it (the first scenes take the next one), and
  the beds run edge to edge from 0 to the end, so the mix never has a silent gap. No query anywhere: a quiet procedural wind + rumble bed.
- a cue sound on every shot with a visible event, a little before the middle of the shot (where the action usually lands).
- each sound comes from the studio's own CC0 library (config/sound_library.yaml) when a keyword matches; else the edit asks Freesound (free
  key, CC0 / CC BY only) for the scene's query; else the procedural bed.
The edit then ducks the music and the beds under the narration and masters to -14 LUFS (workers/activities/mixing.py, two-pass loudnorm).

ElevenLabs sound effects are paid: AUDIO_ELEVENLABS_SFX stays off, and when it is on this build still does not call it (the summary says so).
The plan is stored in video.plan_json under "soundPlan"; a redo of AUDIO writes it again and the edit after it uses the new one.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

import yaml

from studio.production.support import StageSupport
from studio.workflow.types import StageResult

CUE_AT = 0.4  # the cue sits at 40% of the shot (the action of a 5 s clip lands around 2 s)
WORD = re.compile(r"[a-z]+")


def load_library(path: Path) -> dict[str, Any]:
    """{"beds": [...], "cues": [...]} with absolute file paths; files that are not on this laptop are left out. Missing config: empty."""
    out: dict[str, Any] = {"beds": [], "cues": []}
    if not path.is_file():
        return out
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    root = Path(str(doc.get("root") or ""))
    for s in doc.get("sounds") or []:
        f = root / str(s.get("file") or "")
        if not s.get("file") or not f.is_file():
            continue
        uses = s.get("use") if isinstance(s.get("use"), list) else [s.get("use")]
        entry = {"file": str(f), "keywords": [str(k).lower() for k in s.get("keywords") or []], "credit": s.get("credit")}
        for u in uses:
            if u in ("bed", "cue"):
                out[f"{u}s"].append(entry)
    return out


def _words(text: str | None) -> set[str]:
    words = set(WORD.findall((text or "").lower()))
    return words | {w[:-1] for w in words if w.endswith("s") and len(w) > 3}  # "drops" also matches "drop"


def best(entries: list[dict[str, Any]], text: str | None) -> dict[str, Any] | None:
    """The library entry sharing the most keywords with the text, or None when none shares any."""
    words = _words(text)
    scored = [(len(words & set(e["keywords"])), i, e) for i, e in enumerate(entries)]
    top = max(scored, default=None, key=lambda t: (t[0], -t[1]))
    return top[2] if top is not None and top[0] > 0 else None


def build(shots: list[dict[str, Any]], library: dict[str, Any]) -> dict[str, Any]:
    """shots: [{n, scene, startSec, durationSec, sfxQuery, event}] in time order. -> {totalSec, beds[...], cues[...]}"""
    if not shots:
        return {"totalSec": 0.0, "beds": [], "cues": []}
    total = max(s["startSec"] + s["durationSec"] for s in shots)
    scenes: list[dict[str, Any]] = []
    for s in shots:
        if not scenes or scenes[-1]["scene"] != s["scene"]:
            scenes.append({"scene": s["scene"], "startSec": s["startSec"], "query": None})
        q = (s.get("sfxQuery") or "").strip().lower()
        if q and scenes[-1]["query"] is None:
            scenes[-1]["query"] = q
    known = [sc["query"] for sc in scenes if sc["query"]]
    last = known[0] if known else None  # the first scenes without a query take the first one there is
    beds: list[dict[str, Any]] = []
    for sc in scenes:
        q = sc["query"] or last
        last = q
        if beds and beds[-1]["query"] == q:
            continue
        beds.append({"query": q, "startSec": 0.0 if not beds else round(sc["startSec"], 3)})
    for i, b in enumerate(beds):
        b["endSec"] = round(total if i == len(beds) - 1 else beds[i + 1]["startSec"], 3)
        hit = best(library["beds"], b["query"]) if b["query"] else None
        if hit is not None:
            b.update(source="library", file=hit["file"], credit=hit["credit"])
        else:
            b.update(source="freesound" if b["query"] else "procedural", file=None, credit=None)
    cues = []
    for s in shots:
        ev = s.get("event")
        if not ev or not library["cues"]:
            continue
        text = " ".join(str(ev.get(k) or "") for k in ("action", "subject", "endState"))
        hit = best(library["cues"], text) or library["cues"][0]
        cues.append({"shot": s["n"], "atSec": round(s["startSec"] + CUE_AT * s["durationSec"], 3), "action": str(ev.get("action") or ""),
                     "file": hit["file"], "credit": hit["credit"]})
    return {"totalSec": round(total, 3), "beds": beds, "cues": cues}


class SoundStage(StageSupport):
    def __init__(self, d: Any, library_path: Path, elevenlabs_sfx: bool = False):
        super().__init__(d)
        self.library_path, self.elevenlabs_sfx = library_path, elevenlabs_sfx

    def _shots(self, video_id: uuid.UUID) -> list[dict[str, Any]]:
        rows = self.db.rows(
            """
            SELECT s.scene_id, s.duration_target_sec, s.prompt_json::text AS prompt_json
            FROM shot s JOIN scene sc ON sc.id = s.scene_id WHERE sc.video_id = %(v)s ORDER BY sc.ord, s.ord
            """,
            {"v": video_id},
        )
        out, end = [], 0.0
        for n, r in enumerate(rows, 1):
            p = json.loads(r["prompt_json"] or "{}")
            st = p.get("startSec")
            start = float(st) if isinstance(st, (int, float)) and not isinstance(st, bool) else end  # same timing rule as the edit
            dur = float(r["duration_target_sec"]) if r["duration_target_sec"] is not None else 3.0
            out.append({"n": n, "scene": str(r["scene_id"]), "startSec": start, "durationSec": dur, "sfxQuery": p.get("sfxQuery"),
                        "event": p.get("visibleEvent")})
            end = max(end, start + dur)
        return sorted(out, key=lambda s: s["startSec"])

    def plan(self, video_id: uuid.UUID, owner_notes: str | None = None) -> StageResult:
        shots = self._shots(video_id)
        if not shots:
            raise RuntimeError("There is no shot plan yet: run the shot plan first, then the audio stage.")
        sp = build(shots, load_library(self.library_path))
        if owner_notes and owner_notes.strip():
            sp["ownerNotes"] = owner_notes.strip()
        self.db.execute("UPDATE video SET plan_json = COALESCE(plan_json, '{}'::jsonb) || CAST(%(p)s AS jsonb), updated_at = now() WHERE id = %(v)s",
                        {"p": json.dumps({"soundPlan": sp}), "v": video_id})
        names = []
        for b in sp["beds"]:
            src = {"library": Path(b["file"]).stem if b.get("file") else "", "freesound": "Freesound", "procedural": "procedural wind"}[b["source"]]
            names.append(f"{b['query'] or 'quiet'} ({src}, {b['startSec']:.0f}-{b['endSec']:.0f} s)")
        summary = (f"Sound plan: {len(sp['beds'])} ambience bed{'' if len(sp['beds']) == 1 else 's'} covering the whole {sp['totalSec']:.0f} s "
                   f"({'; '.join(names)}), {len(sp['cues'])} event cue{'' if len(sp['cues']) == 1 else 's'}"
                   + (f" (shots {', '.join('#' + str(c['shot']) for c in sp['cues'])})" if sp["cues"] else "")
                   + ". The edit ducks the music and ambience under the narration and masters to -14 LUFS. Free.")
        if self.elevenlabs_sfx:
            summary += " AUDIO_ELEVENLABS_SFX is on, but ElevenLabs sound effects are paid and this build does not call them: nothing was spent."
        return StageResult.of(summary, json.dumps(sp, separators=(",", ":")))

    def sound_plan(self, video_id: uuid.UUID) -> dict[str, Any] | None:
        rows = self.db.rows("SELECT plan_json -> 'soundPlan' AS sp FROM video WHERE id = %(v)s", {"v": video_id})
        sp = rows[0]["sp"] if rows else None
        return json.loads(sp) if isinstance(sp, str) else sp
