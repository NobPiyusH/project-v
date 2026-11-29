"""Start a video from a finished plan file (docs/shorts/*.json, e.g. moon-10x-closer-plan.json) instead of letting the paid planner, writer and
director invent one from the prompt (25 Nov 2026).

The plan document is stored in `video.plan_json -> 'imported'` when the video is created (POST /api/videos with `planFile` or `plan`). The
stages stay the same (modes, approvals, redo); only the three LLM calls are replaced, for that video, by the plan's own content, free:

- PLAN: the file's `video` object is the VideoPlan (no LLM).
- CONCEPT / SCRIPT: built from the plan (title, summary, tone; the `script` lines word for word).
- SHOT_PLAN: one shot per beat, with the beat's camera preset, bank ids, continuity and claims. Shot timing follows the plan's per-beat
  startSec / durationSec (ShotStage reads `ImportedPlan.beat_times`), not the narration length: a line may be shorter than its beat.

A video without an `imported` key goes to the real planner, writer and director unchanged (the wrappers delegate everything else).
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from studio.agents.types import Act, AssetPlan, Concept, PlannedShot, Script, ScriptLine, ShotIntent, ShotPlan, VisibleEvent
from studio.config import REPO_ROOT
from studio.planner import narration
from studio.planner.bank import Bank, BankedPlan, ScenePlan, validate
from studio.planner.plan import VideoPlan

IMPORT_KEY = "imported"
PLAN_DIR = REPO_ROOT / "docs" / "shorts"  # a planFile must be a .json inside this folder


class ImportedBeat(BaseModel):
    prompt: str
    camera: str | None = None
    sceneTitle: str | None = None  # noqa: N815
    visibleEvent: VisibleEvent | None = None  # noqa: N815
    intent: ShotIntent | None = None
    assetPlan: AssetPlan | None = None  # noqa: N815
    soundMoment: bool = False  # noqa: N815
    sfxQuery: str | None = None  # noqa: N815  2-4 words for the scene's ambience bed (AUDIO stage); e.g. "night city rain"
    motion: dict | None = None  # staged-sampler settings (workers/pod/server.py MOTION_LIMITS) for this beat's clip
    motionPrompt: str | None = None  # noqa: N815  what moves in the clip, in video-model words; None = built from the visible event + picture prompt
    skyPlate: str | None = None  # noqa: N815  local PNG laid over the clip's sky (SKY_LAYER), under E:\project-data or the repo
    startSec: float = 0.0  # noqa: N815  absolute, from the start of the video
    durationSec: float = 5.0  # noqa: N815
    characterIds: list[str] | None = None  # noqa: N815
    locationIds: list[str] | None = None  # noqa: N815
    continuity: str | None = None
    claims: list[str] | None = None


class ImportedLine(BaseModel):
    text: str
    spoken: bool = True
    startSec: float | None = None  # noqa: N815  absolute
    beat: int | None = None  # 1-based beat this line is spoken over


class ImportedPlan(BaseModel):
    video: VideoPlan
    bank: Bank | None = None
    beats: list[ImportedBeat]
    lines: list[ImportedLine]
    allowUntested: bool = False  # noqa: N815
    width: int = 720
    height: int = 1280
    moonCaption: dict[str, Any] | None = None  # noqa: N815  the plan's overlay.caption (text, startSec, endSec), drawn by the Moon layer
    moon: dict[str, Any] | None = None  # the plan's `moon` block (mode "layer"): composited by the MOON_LAYER stage; None = no such stage
    narrationCheck: dict[str, Any] | None = None  # noqa: N815  spoken-length estimate per line vs its beat (studio/planner/narration.py)

    # ---- what the stages ask of it

    def total_sec(self) -> float:
        return round(sum(b.durationSec for b in self.beats), 3)

    def beat_times(self) -> list[tuple[float, float]]:
        return [(b.startSec, b.durationSec) for b in self.beats]

    def line_starts(self) -> dict[int, float]:
        """Script line index -> the plan's start (a line without one starts with its beat)."""
        out: dict[int, float] = {}
        for i, ln in enumerate(self.lines):
            if ln.startSec is not None:
                out[i] = ln.startSec
            elif ln.beat is not None and 1 <= ln.beat <= len(self.beats):
                out[i] = self.beats[ln.beat - 1].startSec
        return out

    def concept(self) -> Concept:
        v = self.video
        return Concept(logline=v.summary or v.title, bigIdea=v.title, clockLabel="",
                       acts=[Act(title="Imported plan", purpose=v.rationale or "", approxSec=int(self.total_sec()))], emotionalArc=v.tone)

    def script(self) -> Script:
        return Script(lines=[ScriptLine(text=ln.text, act="Imported plan", purpose="plan line", spoken=ln.spoken) for ln in self.lines],
                      voiceName=None, voiceStyle=self.video.voice, musicBrief=self.video.tone)

    def shot_plan(self) -> ShotPlan:
        by_beat = {ln.beat: i for i, ln in enumerate(self.lines) if ln.beat is not None}
        shots = [PlannedShot(sceneTitle=b.sceneTitle or self.video.title or "Scene", lineIndex=by_beat.get(i + 1), durationSec=b.durationSec, shotType="wide",
                             cameraMove=b.camera, description=f"Beat {i + 1}: " + b.prompt.split(".")[0][:140],
                             keyframePrompt=b.prompt, visibleEvent=b.visibleEvent, intent=b.intent, assetPlan=b.assetPlan,
                             motionPrompt=b.motionPrompt or (b.visibleEvent.motion_prompt(b.prompt) if b.visibleEvent else b.prompt),
                             priority="hero" if i == 0 else "standard",
                             characterIds=b.characterIds, locationIds=b.locationIds, continuity=b.continuity, claims=b.claims,
                             motion=b.motion, skyPlate=b.skyPlate, sfxQuery=b.sfxQuery)
                 for i, b in enumerate(self.beats)]
        return ShotPlan(shots=shots, bank=self.bank)


def parse(doc: dict[str, Any]) -> ImportedPlan:
    """Plan document -> ImportedPlan. Raises ValueError with every problem found (bad bank, unknown ids, timings that leave a gap, an
    unknown or untested camera preset, a script line on a missing beat)."""
    from studio.production import camera

    for key in ("video", "scenes", "script"):
        if key not in doc:
            raise ValueError(f"plan has no '{key}'")
    gen = doc.get("generation") or {}
    allow = bool(gen.get("allowUntested"))
    banked = BankedPlan(bank=Bank(**doc["bank"]) if doc.get("bank") else None, scenes=[ScenePlan(**s) for s in doc["scenes"]])
    problems = validate(banked)
    beats: list[ImportedBeat] = []
    cams = gen.get("cameraPresets")
    offset = 0.0
    for number, (sc, source_scene) in enumerate(zip(banked.scenes or [], doc["scenes"], strict=True), 1):
        scene_beats = sc.beats or []
        title = f"Scene {number}"
        if source_scene.get("title"):
            title += f" · {source_scene['title']}"
        for b, source_beat in zip(scene_beats, source_scene.get("beats") or [], strict=True):
            raw_event = source_beat.get("visibleEvent")
            event = VisibleEvent.model_validate(raw_event) if raw_event is not None else None
            raw_intent = source_beat.get("intent")
            intent = ShotIntent.model_validate(raw_intent) if raw_intent is not None else None
            raw_assets = source_beat.get("assetPlan")
            asset_plan = AssetPlan.model_validate(raw_assets) if raw_assets is not None else None
            if asset_plan is not None and (asset_problem := asset_plan.problem(None)):
                problems.append(f"Beat {len(beats) + 1} {asset_problem}")
            if intent is not None and intent.purpose == "action" and event is None:
                problems.append(f"Beat {len(beats) + 1} needs a visible event for its action")
            from workers.pod.server import motion_errors
            problems += [f"Beat {len(beats) + 1} {e}" for e in motion_errors(source_beat.get("motion"))]
            if event is not None and (problem := event.problem()):
                problems.append(f"Beat {len(beats) + 1} {problem}")
            if source_beat.get("skyPlate") is not None:
                from studio.production.sky_stage import plate_problem
                if (plate := plate_problem(source_beat.get("skyPlate"))) is not None:
                    problems.append(f"Beat {len(beats) + 1} {plate}")
            beats.append(ImportedBeat(prompt=b.prompt or "", startSec=round(offset + (b.startSec or 0.0), 3),
                                      durationSec=5.0 if b.durationSec is None else b.durationSec, characterIds=b.characterIds,
                                      locationIds=b.locationIds, continuity=b.continuity, claims=b.claims, sceneTitle=title,
                                      visibleEvent=event, intent=intent, assetPlan=asset_plan,
                                      soundMoment=source_beat.get("soundMoment", False),
                                      motionPrompt=(source_beat.get("motionPrompt") or "").strip() or None,
                                      motion=source_beat.get("motion"),
                                      skyPlate=(source_beat.get("skyPlate") or "").strip() or None,
                                      sfxQuery=(source_beat.get("sfxQuery") or "").strip() or None))
        offset += sc.lengthSec if sc.lengthSec is not None else sum((b.durationSec or 5.0) for b in scene_beats)
    if not beats:
        problems.append("plan has no beats")
    if cams is not None:
        if not isinstance(cams, list) or len(cams) != len(beats):
            problems.append(f"generation.cameraPresets must list one preset per beat ({len(beats)})")
        else:
            for b, c in zip(beats, cams, strict=True):
                b.camera = c
    try:
        camera.check([b.camera for b in beats if b.camera], allow)
    except (ValueError, KeyError) as e:
        problems.append(str(e.args[0] if e.args else e))
    lines = [ImportedLine(text=str(s.get("text", "")), spoken=s.get("spoken", True), startSec=s.get("startSec"), beat=s.get("beat")) for s in doc["script"]]
    if not lines or any(not ln.text.strip() for ln in lines):
        problems.append("plan script must have at least one line and no blank line")
    problems += [f"script line {i + 1}: beat {ln.beat} does not exist" for i, ln in enumerate(lines) if ln.beat is not None and not 1 <= ln.beat <= len(beats)]
    try:
        video = VideoPlan(**doc["video"])
    except Exception as e:  # noqa: BLE001 - pydantic's message names the field
        problems.append(f"video: {e}")
        video = VideoPlan()
    moon = doc.get("moon")
    if moon is not None:
        layer = moon.get("layer") if isinstance(moon, dict) else None
        if not isinstance(moon, dict) or moon.get("mode") != "layer" or not isinstance(layer, dict):
            problems.append("moon: needs mode 'layer' and a 'layer' object")
        elif layer.get("imagePath") is not None and not isinstance(layer["imagePath"], str):
            problems.append("moon.layer.imagePath must be a text path to a local picture")
    if problems:
        raise ValueError("; ".join(problems))
    check = None if (video.narration == "none" or not lines) else narration.check_plan(lines, beats, video.language).as_dict()
    return ImportedPlan(video=video, bank=banked.bank, beats=beats, lines=lines, allowUntested=allow,
                        width=int(gen.get("width", 720)), height=int(gen.get("height", 1280)),
                        moon=moon if isinstance(moon, dict) else None, narrationCheck=check,
                        moonCaption=((doc.get("overlay") or {}).get("caption") if isinstance(doc.get("overlay"), dict) else None))


def read_plan_file(name: str) -> dict[str, Any]:
    """A plan file by name: only a .json file inside docs/shorts (the route must not read arbitrary files)."""
    path = (PLAN_DIR / Path(name).name) if "/" not in name.replace("\\", "/") else (REPO_ROOT / name)
    path = path.resolve()
    if path.suffix != ".json" or PLAN_DIR.resolve() not in path.parents:
        raise ValueError("planFile must be a .json file inside docs/shorts")
    if not path.is_file():
        raise ValueError(f"plan file not found: {path.name}")
    return json.loads(path.read_text(encoding="utf-8"))


def validate_doc(doc: dict[str, Any]) -> dict[str, Any]:
    """The plan validation result the dashboard shows before a video is created: {ok, problems, warnings, narration}. Never raises: a plan
    that does not load comes back with ok=False and its problems. A narration line more than 25% longer than its beat is a problem; more
    than 10% is a warning (plain words, studio/planner/narration.py)."""
    try:
        imp = parse(doc)
    except ValueError as e:
        return {"ok": False, "problems": str(e).split("; "), "warnings": [], "narration": None}
    nc = imp.narrationCheck
    problems = [] if nc is None else list(nc["problems"])
    warnings = ([] if nc is None else list(nc["warnings"])) + camera_warnings(doc)
    narrated = set()
    if imp.video.narration != "none":
        for line in imp.lines:
            if line.beat is not None:
                narrated.add(line.beat)
            elif line.startSec is not None:
                narrated.update(i for i, b in enumerate(imp.beats, 1) if b.startSec <= line.startSec < b.startSec + b.durationSec)
    for i, beat in enumerate(imp.beats, 1):
        if beat.visibleEvent is None and beat.intent is None:
            warnings.append(f"Beat {i} has no structured visible event.")
        if imp.video.narration != "none" and i not in narrated and not beat.soundMoment:
            warnings.append(f"Beat {i} has no narration or marked sound moment.")
        if imp.video.format == "short" and not 2 <= beat.durationSec <= 4:
            warnings.append(f"Beat {i} is {beat.durationSec:g} s. Aim for 2–4 s in Shorts.")
    warnings += lookalike_warnings(imp.beats) + static_wording_warnings(imp.beats) + event_gap_warnings(imp.beats)
    return {"ok": not problems, "problems": problems, "warnings": warnings, "narration": nc}


_STOP = frozenset(["a", "an", "the", "of", "in", "on", "at", "to", "and", "or", "with", "from", "into", "over", "under", "by", "for", "is", "are", "as", "its", "it", "this", "that", "very", "slow", "slowly", "camera", "shot", "frame", "cinematic", "realistic", "photorealistic", "4k", "8k", "vertical", "lighting", "light", "soft"])


def _words(text: str) -> set[str]:
    return {w for w in "".join(c.lower() if c.isalnum() else " " for c in text).split() if len(w) > 2 and w not in _STOP}


def lookalike_warnings(beats: list[ImportedBeat], limit: float = 0.7) -> list[str]:
    """Two beats whose pictures are described with mostly the same words come out as near-identical keyframes (the ant film's 18 versions
    of one dark meadow, 25 Nov 2026), and no camera move makes anything happen between them. Word overlap of the keyframe prompts
    (shared / all words) at or above `limit` is flagged. A text check before any picture is paid for; a picture check can follow later."""
    out = []
    ws = [_words(b.prompt) for b in beats]
    for i in range(len(beats)):
        for j in range(i + 1, len(beats)):
            a, b = ws[i], ws[j]
            if a and b and len(a & b) / len(a | b) >= limit:
                out.append(f"Beats {i + 1} and {j + 1} describe nearly the same picture; give each a different subject, place or shot size")
    return out


_STATIC = ("same scene", "nothing moving", "nothing moves", "barely", "very slightly", "very calm", "almost still", "motionless",
           "nothing happens", "still view", "still ground", "still shot")


def static_wording_warnings(beats: list[ImportedBeat]) -> list[str]:
    """The ant film's prompts asked for stillness in different words ("Same scene continuing: the dew beads tremble very slightly, the
    grass barely moves"), so word overlap alone missed them. Video models already under-move; a prompt that asks for no change gets none."""
    out = []
    for i, b in enumerate(beats, 1):
        hits = [p for p in _STATIC if p in b.prompt.lower()]
        if hits:
            out.append(f"Beat {i} asks for almost no change ({', '.join(repr(h) for h in hits[:3])}); write one clear thing that happens")
    return out


def event_gap_warnings(beats: list[ImportedBeat], max_gap: float = 7.0) -> list[str]:
    """Viewers swipe away when nothing visibly happens: at most `max_gap` seconds between visible events (research report, 25 Nov 2026,
    change 12), and the first one inside the opening 3 s (the hook)."""
    out = []
    times = [b.startSec for b in beats if b.visibleEvent is not None]
    total = round(sum(b.durationSec for b in beats), 3) if beats else 0.0
    if beats and (not times or times[0] > 3.0):
        out.append("Nothing visibly happens in the first 3 s; open with an event (the hook)")
    edges = ([0.0] if not times or times[0] > 0 else []) + times + [total]
    for a, b in zip(edges, edges[1:], strict=False):
        if b - a > max_gap:
            out.append(f"No visible event for {b - a:g} s ({a:g}–{b:g} s); keep gaps under {max_gap:g} s")
    return out


def camera_warnings(doc: dict[str, Any]) -> list[str]:
    """A scene whose beats use different camera moves jerks every beat (left, straight, left on the ant film, 25 Nov 2026). One move per scene
    (or a chained clip that continues it) reads as one smooth shot. A warning, not an error: the owner may want the change."""
    cams = (doc.get("generation") or {}).get("cameraPresets")
    if not isinstance(cams, list):
        return []
    out, i = [], 0
    for n, sc in enumerate(doc.get("scenes") or [], start=1):
        k = len(sc.get("beats") or [])
        used = cams[i:i + k]
        i += k
        if len(set(used)) > 1:
            out.append(f"scene {n} changes camera move inside the scene ({' then '.join(map(str, used))}): it will jerk at the cut; use one move for the whole scene")
    return out


def initial_plan_json(doc: dict[str, Any]) -> str:
    """The value stored in video.plan_json at creation (validated first). The PLAN stage keeps the key when it writes the real plan."""
    imp = parse(doc)
    if imp.narrationCheck is not None and imp.narrationCheck["problems"]:  # only at creation: a stored plan must still load later
        raise ValueError("; ".join(imp.narrationCheck["problems"]))
    return json.dumps({IMPORT_KEY: doc}, separators=(",", ":"))


def title_of(doc: dict[str, Any]) -> str:
    return str((doc.get("video") or {}).get("title") or doc.get("title") or "Imported plan")


def load(db: Any, video_id: uuid.UUID) -> ImportedPlan | None:
    rows = db.rows("SELECT (plan_json -> 'imported')::text AS i FROM video WHERE id = %(v)s", {"v": video_id})
    if not rows or rows[0]["i"] is None:
        return None
    raw = rows[0]["i"]
    return parse(json.loads(raw) if isinstance(raw, str) else raw)


class _Wrapper:
    def __init__(self, inner: Any, db: Any):
        self._inner, self._db = inner, db

    def __getattr__(self, name: str) -> Any:  # everything not replaced goes to the real object
        return getattr(self._inner, name)


class ImportedPlanner(_Wrapper):
    def __init__(self, inner: Any, db: Any, moon_layer: bool = True):
        super().__init__(inner, db)
        self._moon_layer = moon_layer  # MOON_LAYER flag: on by default, but the stage only runs for a plan that has a moon block

    def plan(self, video_id, prompt: str, owner_notes: str | None):
        imp = load(self._db, video_id)
        if imp is None:
            return self._inner.plan(video_id, prompt, owner_notes)
        from studio.planner.planner import Outcome, stages_for

        plan = self._inner.normalise(imp.video, prompt)
        return Outcome(plan, stages_for(plan, moon=self._moon_layer and imp.moon is not None), "imported plan")


class ImportedWriter(_Wrapper):
    def concept(self, video_id, prompt, plan, facts, owner_notes):
        imp = load(self._db, video_id)
        return self._inner.concept(video_id, prompt, plan, facts, owner_notes) if imp is None else imp.concept()

    def script(self, video_id, prompt, plan, concept, facts, owner_notes):
        imp = load(self._db, video_id)
        return self._inner.script(video_id, prompt, plan, concept, facts, owner_notes) if imp is None else imp.script()


class ImportedDirector(_Wrapper):
    def plan(self, video_id, plan, concept, lines, bpm, total_sec, owner_notes):
        imp = load(self._db, video_id)
        return self._inner.plan(video_id, plan, concept, lines, bpm, total_sec, owner_notes) if imp is None else imp.shot_plan()
