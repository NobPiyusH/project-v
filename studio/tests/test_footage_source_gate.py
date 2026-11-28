"""Selected footage must carry structured source provenance into the asset gate."""
import json

import pytest

from studio.media.types import FootageCandidate, FootageFetchResult, FootageSearchResponse, FootageSearchResult
from studio.production.finishing_stages import FootageStage
from studio.production.source_assets import report, shot_report
from studio.tests.pworld import make_deps, seed_video
from studio.tests.test_video_stage import shot as make_shot


@pytest.mark.parametrize("source,credit,should_pass", [
    ("NASA-id", "NASA scientist", True),
    ("commons:File:old.webm", "Photographer / CC BY 4.0", True),
    ("commons:File:unknown.webm", None, False),
])
def test_selected_footage_gate_checks_real_provenance(scratch_db, source, credit, should_pass):
    video = seed_video(scratch_db)
    shot = make_shot(scratch_db, video, 0, 3)
    prompt = {"assetPlan": {"assets": [{"role": "final", "kind": "archive", "requirement": "Historical footage",
              "rightsCheck": "verify_licence"}]}}
    scratch_db.execute("UPDATE shot SET prompt_json = CAST(%(p)s AS jsonb) WHERE id = %(s)s",
                       {"p": json.dumps(prompt), "s": shot})
    stage = FootageStage(make_deps(scratch_db))
    candidate = FootageCandidate(source, "Historical view", "", credit, None, None, None)
    stage.save_candidates(video, FootageSearchResponse([FootageSearchResult(str(shot), "historical", [candidate], None)]))
    request = stage.fetch_request(video, shot, source, None)
    stage.save_footage(video, request, FootageFetchResult("s3://b/source.mp4", 720, 1280, 3, 720, 1280, 1, 0, "https://example.org/source"))
    actual = report(scratch_db, shot_report(scratch_db, shot), clips=True)[0]
    assert actual["ready"] is should_pass, actual
    if not should_pass:
        assert "attribution" in str(actual["problems"])
    rows = scratch_db.rows("SELECT p.source_url, p.source_id, p.attribution_text FROM asset a JOIN provenance p ON p.id=a.provenance_id "
                           "JOIN shot s ON s.footage_asset_id=a.id WHERE s.id=%(s)s", {"s": shot})
    assert rows[0]["source_url"] == "https://example.org/source"
    assert rows[0]["source_id"] == source
