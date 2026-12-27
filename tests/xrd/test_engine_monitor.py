"""Synthetic external-engine telemetry, independent of installed solvers."""

from types import SimpleNamespace

from materials_data_studio.modules.xrd import engine_monitor as monitor


def test_two_stages_and_partial_writes(tmp_path):
    events = []
    reader = monitor.EngineMonitor("GSAS-II", 2, lambda *args: events.append(args))
    path = tmp_path / "cycles.jsonl"
    reader.attach(path)
    path.write_bytes(b'[1,"Le Bail",1,100]\n[1,"Le Bail",2,13]\n[1,"Refining parameters",0,null]\n[1,"Ref')
    reader.poll(SimpleNamespace(pid=-1))
    assert len(events) == 3 and events[-1][0] == 50
    with path.open("ab") as stream:
        stream.write(b'inement",1,12]\n[1,"Refinement",2,10]\n')
    reader.poll()
    reader.poll()
    assert len(events) == 5 and [e[0] for e in events[-2:]] == [75, 99]
    assert "Δ" not in events[-2][1]
    assert "Δ -2 pp" in events[-1][1]
    assert "Refinement 2/2" in reader.log()


def test_fullprof_resets_per_evaluation(tmp_path):
    reader = monitor.EngineMonitor("FullProf", 5, None, outer=True)
    for i in (1, 2):
        reader.trial = i
        path = tmp_path / str(i)
        reader.attach(path)
        assert reader.cycle == 0
        path.write_bytes(b">>> CYCLE:  1\n => Rp: 15 Rwp: 14.1 Rexp: 10\nRwp: 14.1\n")
        reader.poll()
        assert reader.cycle == 1 and reader.percent == -1
    assert reader.log().count("14.1%") == 2
    assert "Evaluation 2" in reader.log()


def test_activity_does_not_advance_cycles(monkeypatch):
    events = []
    reader = monitor.EngineMonitor("GSAS-II", 20, lambda *args: events.append(args))
    cpu = SimpleNamespace(user=0, system=0)
    process = SimpleNamespace(pid=1, cpu_times=lambda: cpu)
    monkeypatch.setattr(monitor.psutil, "Process", lambda pid: process)
    for delay in (4, 8, 65):
        monkeypatch.setattr(monitor.time, "monotonic", lambda delay=delay: reader.started + delay)
        cpu.user = min(delay, 8)
        reader.poll(process)
    assert "CPU active" in events[1][1]
    assert "Waiting" in events[-1][1] and "No new solver progress" in events[-1][1]
    assert reader.cycle == reader.percent == 0


def test_signed_correlations_and_degenerate_variance():
    names = ["X", "Y", "Z"]
    assert monitor.correlations(names, [[4, -1.96, 0], [-1.96, 1, 0], [0, 0, 0]]) == [
        "Strong correlation: X / Y (-98.00%)"
    ]
    assert not monitor.correlations(names, None)
