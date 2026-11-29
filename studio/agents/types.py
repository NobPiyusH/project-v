"""Structured outputs the agents ask the LLM for. Port of AgentTypes.

Fields double as the JSON schema shown to the model, so the names stay camelCase (the LLM contract) and are simple.
Missing fields get Java's defaults (null / 0 / false), as Jackson does for records.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from studio.planner.bank import Bank


class Act(BaseModel):
    title: str | None = None
    purpose: str | None = None
    approxSec: int = 0  # noqa: N815


class Concept(BaseModel):
    logline: str | None = None
    bigIdea: str | None = None  # noqa: N815
    clockLabel: str | None = None  # noqa: N815  e.g. "Years since the cloud began to collapse"; empty when no clock
    acts: list[Act] | None = None
    emotionalArc: str | None = None  # noqa: N815


class ScriptLine(BaseModel):
    """One narration line (or, for videos without narration, one visual beat)."""

    text: str | None = None
    act: str | None = None
    purpose: str | None = None
    spoken: bool = False  # false for purely visual beats (no voice)
    delivery: str | None = None  # how to read this line, a few words ("hushed, slow"); optional


class Script(BaseModel):
    lines: list[ScriptLine] | None = None
    voiceName: str | None = None  # noqa: N815  one of the Gemini TTS prebuilt voices offered in the prompt
    voiceStyle: str | None = None  # noqa: N815  how to read it, e.g. "slow, hushed, awe-struck"
    musicBrief: str | None = None  # noqa: N815


class VisibleEvent(BaseModel):
    subject: str
    action: str
    startState: str  # noqa: N815
    endState: str  # noqa: N815

    def problem(self) -> str | None:
        if not all(value.strip() for value in (self.subject, self.action, self.startState, self.endState)):
            return "needs a visible event with a subject, action, start state and end state"
        if " ".join(self.startState.casefold().split()) == " ".join(self.endState.casefold().split()):
            return "needs a visible change between its start and end states"
        return None

    def motion_prompt(self, detail: str | None) -> str:
        event = f"{self.subject.strip()}: starts {self.startState.strip()}, {self.action.strip()}, ends {self.endState.strip()}."
        return f"{event} {(detail or '').strip()}".strip()


class ShotIntent(BaseModel):
    purpose: Literal["action", "evidence", "explanation", "establishing", "reaction", "atmosphere"]
    reviewCriterion: str = Field(min_length=1, pattern=r"\S")  # noqa: N815


class PlannedAsset(BaseModel):
    kind: Literal["generated", "licensed_footage", "owner_asset", "archive", "diagram", "reconstruction"]
    role: Literal["final", "reference", "control", "reconstruction_input"]
    requirement: str = Field(min_length=1, pattern=r"\S")
    rightsCheck: Literal["record_provenance", "verify_licence", "verify_owner_clearance", "verify_public_domain"]  # noqa: N815


class AssetPlan(BaseModel):
    assets: list[PlannedAsset] = Field(min_length=1)
    continuityAnchor: str | None = None  # noqa: N815

    def problem(self, lane: str | None) -> str | None:
        finals = [asset for asset in self.assets if asset.role == "final"]
        if len(finals) != 1:
            return "needs exactly one final asset in its asset plan"
        method = (lane or "ai_video").casefold()
        allowed = {"ai_video": {"generated"}, "stock": {"licensed_footage", "archive"}, "diagram": {"diagram"}}
        if method in allowed and finals[0].kind not in allowed[method]:
            return f"has a final asset that does not match its {method} lane"
        return None


class PlannedShot(BaseModel):
    """lineIndex: the script line this shot covers (None for pure visual/music moments); priority: hero | standard | filler;
    footageQuery: 2-5 exact search words when real footage would show this better; lane: ai_video (default) | diagram |
    stock; sfxQuery: 2-4 words for a background sound; referenceQuery: name of a real subject for real reference photos."""

    sceneTitle: str | None = None  # noqa: N815
    lineIndex: int | None = None  # noqa: N815
    durationSec: float = 0.0  # noqa: N815
    shotType: str | None = None  # noqa: N815
    cameraMove: str | None = None  # noqa: N815
    description: str | None = None
    keyframePrompt: str | None = None  # noqa: N815
    motionPrompt: str | None = None  # noqa: N815
    visibleEvent: VisibleEvent | None = None  # noqa: N815
    intent: ShotIntent | None = None
    assetPlan: AssetPlan | None = None  # noqa: N815
    priority: str | None = None
    overlayText: str | None = None  # noqa: N815
    footageQuery: str | None = None  # noqa: N815
    referenceQuery: str | None = None  # noqa: N815
    sfxQuery: str | None = None  # noqa: N815
    motion: dict | None = None  # staged-sampler settings for this shot's clip (an imported plan's beat "motion"); None = default
    skyPlate: str | None = None  # noqa: N815  a local PNG laid over this shot's sky after the clips (SKY_LAYER step, studio/production/sky_stage.py)
    lane: str | None = None
    # Bank (studio/planner/bank.py), all optional: bank ids this shot uses, what must stay as in the previous shot, and the factual
    # claims its line makes (kept for a later verifier).
    characterIds: list[str] | None = None  # noqa: N815
    locationIds: list[str] | None = None  # noqa: N815
    continuity: str | None = None
    claims: list[str] | None = None

    def stock(self) -> bool:
        return (self.lane or "").lower() == "stock"

    def diagram(self) -> bool:
        return (self.lane or "").lower() == "diagram"


class ShotPlan(BaseModel):
    shots: list[PlannedShot] | None = None
    bank: Bank | None = None  # characters and locations described once; shots name them by id


# ---- Creative Director: story-level review at three levels (shot, paragraph/act, whole video). Scores 1-5.


class ShotCritique(BaseModel):
    """shot: 1-based shot number; literal: illustrates a single word instead of the line's meaning; writing: the picture
    shows (or its prompt asks for) generated lettering; fixPrompt: for any score of 3 or less, a replacement image prompt."""

    shot: int = 0
    meaning: int = 0
    accuracy: int = 0
    continuity: int = 0
    literal: bool = False
    writing: bool = False
    problem: str | None = None
    fixPrompt: str | None = None  # noqa: N815


class ActCritique(BaseModel):
    """shotsToFix: shot numbers that would fix this paragraph's problem (each needs a ShotCritique fixPrompt)."""

    act: str | None = None
    flow: int = 0
    keyMoment: int = 0  # noqa: N815
    continuity: int = 0
    mood: int = 0
    summary: str | None = None
    problem: str | None = None
    shotsToFix: list[int] | None = None  # noqa: N815


class VideoCritique(BaseModel):
    """arc: hook -> build -> payoff -> ending as a whole; variety: no repeated images or ideas."""

    arc: int = 0
    hook: int = 0
    ending: int = 0
    variety: int = 0
    summary: str | None = None
    problem: str | None = None


class CreativeReview(BaseModel):
    video: VideoCritique | None = None
    acts: list[ActCritique] | None = None
    shots: list[ShotCritique] | None = None
