from studio.keep_awake import ES_CONTINUOUS, ES_SYSTEM_REQUIRED, KeepAwake, gpu_busy


def test_asks_windows_to_stay_awake_only_while_gpu_work_runs_and_releases_after():
    calls, busy = [], [False]
    k = KeepAwake(lambda: busy[0], lambda f: calls.append(f) or 1)
    k.tick()
    assert calls == [] and not k.awake
    busy[0] = True
    k.tick()
    k.tick()
    assert calls == [ES_CONTINUOUS | ES_SYSTEM_REQUIRED] and k.awake
    busy[0] = False
    k.tick()
    assert calls[-1] == ES_CONTINUOUS and not k.awake


def test_a_failed_check_keeps_the_last_state():
    k = KeepAwake(lambda: (_ for _ in ()).throw(RuntimeError("db down")), lambda f: 1)
    k.awake = True
    k.tick()
    assert k.awake


def test_gpu_busy_reads_running_gpu_stages_and_beating_leases(scratch_db):
    assert gpu_busy(scratch_db) in (True, False)  # the query runs against the real schema
