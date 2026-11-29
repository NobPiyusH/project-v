import pytest
from temporalio.exceptions import ApplicationError

from studio.gpu.broker.broker import NoGpuAvailableError
from studio.workflow import no_retry


def test_a_gpu_refusal_fails_at_once_with_its_plain_reason():
    def refuse():
        raise NoGpuAvailableError("This month's RunPod limit ($15, set by you) is used up")

    with pytest.raises(ApplicationError) as e:
        no_retry.call(refuse)
    assert e.value.non_retryable and e.value.type == "NoGpuAvailableError" and "RunPod limit" in str(e.value)


def test_other_errors_and_results_pass_through():
    assert no_retry.call(lambda a, b: a + b, 1, 2) == 3

    def boom():
        raise RuntimeError("network blip")

    with pytest.raises(RuntimeError, match="network blip"):
        no_retry.call(boom)
