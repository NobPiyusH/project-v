"""Shot plan (HANDOVER §10: Director). Timing is refined afterwards in code (snapping to the music's beats). Port of DirectorAgent."""

from __future__ import annotations

from dataclasses import dataclass

from studio.agents.jfmt import fixed
from studio.agents.types import Concept, ShotPlan
from studio.agents.writer import blank, notes
from studio.planner.plan import VideoPlan
from studio.planner.presets import StylePresets

STOCK_RULE = """- lane may also be "stock": a REAL stock video clip (Pexels, Pixabay, Wikimedia Commons) of ordinary things that are easy to
  film: a living room, hands at a workbench, a factory floor, an antenna at sunset, a street, a family in a dim room.
  Use it for realistic everyday places, objects and people-doing-things, never for mechanisms (those are diagrams), never for
  imaginary or abstract scenes, never when a specific brand, logo, famous person or exact historical moment is needed.
  The description is the search text: say plainly what is filmed. ALWAYS also fill keyframePrompt and motionPrompt for a stock
  shot: they are used if no real clip is found.
"""

DIAGRAM_RULE = """- lane: "ai_video" (default) or "diagram". Use "diagram" for a shot whose line explains HOW something works
  (parts, flows, layers, signals, colour mixing, a process step by step): it is drawn as an animated, labelled
  diagram, accurate by construction. Never use it for atmosphere, people or places; AI video hallucinates
  mechanisms, so a mechanism shot must be "diagram". A diagram shot's keyframePrompt/motionPrompt may be empty;
  its description must say exactly what the diagram shows and in what order. Diagram shots last 5-12 seconds.
"""


BANK_RULE = """- bank: when the same character, creature, object or place appears in more than one shot, describe it ONCE in the top-level
  "bank" ({"characters": [{"id", "description"}], "locations": [{"id", "description"}]}) with a fixed, concrete visual description
  (shape, colour, material, size, markings). The studio pastes that description word for word into every shot that uses it, so never
  re-describe it inside a shot; instead list its id in the shot's characterIds / locationIds. Ids are short lowercase words. Use only
  ids you defined. Leave both lists empty for shots that show none of them.
- continuity: one short sentence on what must stay the same as in the previous shot (the creature's colours, the light, the
  direction of travel); empty for the first shot or a deliberate change of place.
- claims: the plain factual claims the shot's narration line makes (dates, numbers, names, cause and effect), one short sentence
  each, so they can be checked later; empty when the line states no fact.
"""


@dataclass
class TimedLine:
    """A script line with its real narration length, as measured from the generated voice."""

    index: int
    text: str
    spoken: bool
    duration_sec: float


class DirectorAgent:
    def __init__(self, llm, presets: StylePresets, story_model: str = "", diagram_lane: bool = False, stock_lane: bool = False,
                 shot_bank: bool = True):
        self._llm, self._presets, self._story_model = llm, presets, story_model
        self._diagram_lane, self._stock_lane = diagram_lane, stock_lane  # VIDEO_DIAGRAM_LANE / VIDEO_STOCK_LANE (default off)
        self._shot_bank = shot_bank  # VIDEO_SHOT_BANK (default on): the character/location bank rules in the prompt

    def plan(self, video_id, plan: VideoPlan, concept: Concept, lines: list[TimedLine], bpm: float, total_sec: float,
             owner_notes: str | None) -> ShotPlan:
        preset = self._presets.by_id_or_default(plan.stylePreset)
        is_short = plan.format == "short"
        pacing = "fast cuts: shots of 1.5-3 seconds" if is_short else "cinematic pacing: shots of 4-9 seconds, longer for awe moments"
        beat = fixed(60.0 / bpm if bpm > 0 else 0.5, 2)
        extra = (DIAGRAM_RULE if self._diagram_lane and plan.aspectRatio == "16:9" else "") + (STOCK_RULE if self._stock_lane else "") + (
            BANK_RULE if self._shot_bank else "")
        system = f"""You are the director of a premium documentary studio. Style preset: {preset.name} ({preset.description}).
Break the video into an ordered list of shots covering exactly {fixed(total_sec, 0)} seconds in total, with {pacing}.
Every script line must be covered: set lineIndex on the shot(s) during which that line is heard, in order;
a spoken line's shots must together last at least its duration plus ~0.5 s. Use lineIndex null for
music-only moments. Music tempo is about {fixed(bpm, 0)} BPM: prefer durations that are multiples of one beat ({beat} s).
For each shot write:
- sceneTitle: use the same title for consecutive shots in one scene, and a distinct title for each new scene.
- description: what we see, in plain words
- keyframePrompt: a rich, self-contained image prompt for the FIRST frame (subject, composition, lens,
  light, colour, atmosphere). Never mention the camera move. Never ask for text, words, letters,
  numbers, titles, signs, logos, or clock or screen digits: image and video models can't spell, so
  anything the viewer must read goes in overlayText (the edit draws it). Never depict real people.
- intent: choose purpose from action, evidence, explanation, establishing, reaction, atmosphere. Give every shot a
  reviewCriterion that describes one concrete thing a viewer should see, hear or understand. Use an available lane
  for the production method and footageQuery where real footage is needed.
- assetPlan: list every source or control asset the shot needs. Each item has kind (generated,
  licensed_footage, owner_asset, archive, diagram, reconstruction), role (final, reference, control,
  reconstruction_input), a concrete requirement, and rightsCheck (record_provenance, verify_licence,
  verify_owner_clearance, verify_public_domain). There must be exactly one final asset. A stock final must be
  licensed_footage or archive; a diagram final must be diagram; an ai_video final must be generated (footageQuery
  remains an optional footage alternative). Add reference/control/reconstruction inputs when
  identity, factual appearance, continuity, or archive reconstruction depends on them. Set continuityAnchor to the
  asset or visual property that must stay stable across related shots, otherwise empty.
- visibleEvent: for action shots (including a generated fallback for stock), name the subject, action, startState
  and endState. Make the first frame show the start state. Camera movement alone does not count.
  Other purposes can use a held moment. Omit visibleEvent for drawn diagrams.
- motionPrompt: describe how the on-screen action plays out, with timing and physical details. Describe only the camera move named in cameraMove.
- cameraMove: one of push_in, pull_out, orbit, drift_left, drift_right, crane_up, crane_down, static, flythrough.
  Use the same sceneTitle and camera direction and speed across consecutive shots in a scene.
- shotType: extreme_wide, wide, medium, close_up, macro, aerial, pov
- priority: "hero" for the 10-20% of shots that matter most (opening, reveals, climax, ending), else "standard"
- overlayText: short on-screen text such as the clock value ("13.8 billion years ago"), or empty
- footageQuery: whenever a REAL recording of this exact thing is likely to exist and would show the
  line as well as or truer than a generated image (it is free, and real footage reads as authentic):
  space (the real Sun, Earth from orbit, launches, telescope views) from NASA, or real nature, animals,
  insects, plants, weather, microscopy, lab experiments, places, historic events and expeditions (e.g.
  NOAA deep-sea dives) from Wikimedia Commons. In science videos, aim for roughly a quarter of the
  shots where it fits. 2-5 exact search words, such as "solar flare SDO", "Okeanos Explorer",
  "firefly bioluminescence". Otherwise empty. Always for a real event or "first ever" claim. Never for
  imaginary, dreamlike or abstract scenes, and never for hero shots that need a specific composition.
- sfxQuery: 2-4 words for a quiet background sound that makes the shot feel real ("underwater
  ambience", "train interior", "wind over grass", "crackling fire"); keep the same words across
  consecutive shots in one place so the ambience flows. Empty for silence or pure music moments.
- referenceQuery: for a shot showing a real creature, object or place that must look accurate, its
  name for finding real reference photos, scientific name when it has one (e.g. "Melanocetus
  johnsonii", "Architeuthis dux", "Hubble Space Telescope"). Otherwise empty.
Keep a continuous visual flow between consecutive shots (scale, direction, colour).
{extra}Return only the JSON object."""
        user = [f"Title: {plan.title}. Aspect ratio {plan.aspectRatio}.\n", f"Concept: {concept.logline}\nBig idea: {concept.bigIdea}\n"]
        if not blank(concept.clockLabel):
            user.append(f"On-screen clock: {concept.clockLabel}\n")
        user.append("Script lines (index | spoken | seconds | text):\n")
        for line in lines:
            user.append(f"{line.index} | {'voice' if line.spoken else 'visual'} | {fixed(line.duration_sec, 1)} | {line.text}\n")
        user.append(notes(owner_notes))
        result = self._llm.call(video_id, "SHOT_PLAN", system, "".join(user), ShotPlan, self._story_model)
        scene = None
        scene_move = None
        for number, shot in enumerate(result.shots or [], start=1):
            title = (shot.sceneTitle or "").strip().casefold()
            if title != scene:
                scene, scene_move = title, None
            if shot.lane not in (None, "ai_video", "diagram", "stock"):
                raise ValueError(f"Shot {number} requests an unsupported production method.")
            if shot.diagram() and (not self._diagram_lane or plan.aspectRatio != "16:9"):
                raise ValueError(f"Shot {number} needs the diagram lane enabled on a 16:9 video.")
            if shot.stock() and not self._stock_lane:
                raise ValueError(f"Shot {number} needs the stock footage lane enabled.")
            if shot.intent is not None:
                if shot.assetPlan is None:
                    raise ValueError(f"Shot {number} needs an asset plan.")
                asset_problem = shot.assetPlan.problem(shot.lane)
                if asset_problem:
                    raise ValueError(f"Shot {number} {asset_problem}.")
            if shot.diagram():
                continue
            event = shot.visibleEvent
            needs_event = shot.intent is None or shot.intent.purpose == "action"
            problem = event.problem() if event else "needs a visible event" if needs_event else None
            if problem:
                raise ValueError(f"Shot {number} {problem}.")
            move = (shot.cameraMove or "").strip().casefold()
            if move:
                if scene_move and scene_move != move:
                    raise ValueError(f"Shot {number} changes the camera move inside its scene.")
                scene_move = move
                shot.cameraMove = move
            if event:
                shot.motionPrompt = event.motion_prompt(shot.motionPrompt)
        return result
