"""Time-skipping Temporal proof for selected-reference refusal."""
import asyncio
from concurrent.futures import ThreadPoolExecutor

from temporalio import activity
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from studio.tests.test_video_workflow import FakeControl, ProducerActivitiesStub
from studio.workflow import queues
from studio.workflow import video_production as vp
from studio.workflow.activities import activity_functions


def test_provider_refusal_finishes_without_save_retry():
    async def run():
        env = await WorkflowEnvironment.start_time_skipping()
        control = FakeControl()
        calls = []
        def request(video_id, shot_ids, owner_notes, policy):
            return {"videoId": video_id, "jobs": [{"shotId": shot_ids[0], "referenceAssets": [{"assetId": "owned"}]}]}
        control.shot_keyframe_request = request
        @activity.defn(name="generate_keyframes")
        def generate(request):
            calls.append(request)
            return {"results": [{"shotId": "s1", "uri": None, "error": "403 billing refused"}]}
        with ThreadPoolExecutor(max_workers=4) as pool:
            async with Worker(env.client, task_queue=queues.CONTROL, workflows=vp.WORKFLOWS,
                              activities=activity_functions(control, ProducerActivitiesStub()), activity_executor=pool), \
                    Worker(env.client, task_queue=queues.MEDIA, activities=[generate], activity_executor=pool):
                try:
                    result = await env.client.execute_workflow(
                        queues.SHOT_REDO_WORKFLOW, {"videoId": "v", "shotIds": ["s1"], "policy": "PREMIUM"},
                        id="reference-refusal", task_queue=queues.CONTROL)
                    assert "403 billing refused" in result["summary"]
                    assert control.events[-1] == "SHOTS:[s1]:FAILED"
                    assert control.ran.count("KEYFRAMES") == 0
                    assert len(calls) == 1 and calls[0]["singleAttempt"] is True
                finally:
                    await env.shutdown()
    asyncio.run(run())
