"""Aşama 10.6 - ayrı AI süreci mimarisi testleri (çevrimdışı, sentetik; GNS3/Controller gerekmez).
Çalıştır: ml/.venv/bin/python -m pytest -q ml/tests"""
import json, os, signal, subprocess, sys, tempfile, time
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "ml")); sys.path.insert(0, str(Path(__file__).parent))
pytest.importorskip("sklearn")
from test_anomaly_agent import metric, Clock, LOG
from agents.anomaly_agent import AnomalyDetectionAgent, ANOMALY_PREDICTION, DEFAULT_MODEL
from utils.ai_bridge import AIEventForwarder, AIEventReceiver
from utils.event_bus import EventBus, PORT_METRICS, LINK_FAILURE, LINK_UP, PORT_HEALTH_CHANGED, TIMER_TICK

VOLATILE = ("inference_ms", "predicted_at_utc")
PY = ROOT / "ml" / ".venv" / "bin" / "python"
if not PY.exists():
    PY = Path(sys.executable)          # temiz klon: testi çalıştıran yorumlayıcı
# RF modeli .gitignore kapsamındadır; temiz klonda yoktur (yeniden üretim: ml/.venv/bin/python ml/train_final.py)
needs_model = pytest.mark.skipif(not Path(DEFAULT_MODEL).exists(), reason="RF modeli yok: ml/train_final.py çalıştırın")


def scenario(emit, clk):
    """Çeşitli yük + arıza onayı içeren sentetik akış; emit(event, payload)."""
    for w, mbps in enumerate([0, 0, 5, 20, 20, 0, 0, 0]):
        if w == 6:
            emit(LINK_FAILURE, {"src_dpid": 1, "dst_dpid": 2})
        if w == 7:
            emit(PORT_HEALTH_CHANGED, {"dpid": 1, "port_no": 3, "old_state": "HEALTHY", "new_state": "FAILED"})
        for i in range(59):
            emit(PORT_METRICS, metric(1 + i // 16, i % 16 + 1, mbps + (i % 3) * 0.1, mbps * 100 + i))
        clk.t += 5
    emit(TIMER_TICK, {})


def strip(preds):
    return [{k: v for k, v in p.items() if k not in VOLATILE} for p in preds]


@needs_model
def test_bridged_predictions_identical_to_in_process():
    # 1) doğrudan (10.6 ilk sürüm)
    bus, clk = EventBus(LOG), Clock()
    AnomalyDetectionAgent(bus, LOG, clock=clk)
    direct = []; bus.subscribe(ANOMALY_PREDICTION, direct.append)
    scenario(bus.publish, clk)
    # 2) Controller EventBus -> forwarder -> UNIX soket -> alıcı -> AI EventBus -> aynı ajan
    cbus, abus, clk2 = EventBus(LOG), EventBus(LOG), Clock()
    AnomalyDetectionAgent(abus, LOG, clock=clk2)
    bridged = []; abus.subscribe(ANOMALY_PREDICTION, bridged.append)
    path = os.path.join(tempfile.mkdtemp(), "a.sock")
    rx = AIEventReceiver(abus, path, LOG, tick_sec=0.01)
    fwd = AIEventForwarder(cbus, path, LOG)
    def emit(ev, p):
        cbus.publish(ev, p)
        rx.poll_once()
    try:
        scenario(emit, clk2)
    finally:
        rx.close()
    assert len(direct) >= 6 and fwd.dropped == 0
    assert strip(direct) == strip(bridged)
    assert {"NORMAL", "LOAD", "CONGESTION", "FAILURE", "UNKNOWN", "FAILURE_CONFIRMED"} & \
        {p["assessment"] for p in bridged}                       # çıktılar tanımlı sınıflarda
    assert any(p["assessment"] == "FAILURE_CONFIRMED" for p in bridged)   # Failure Agent onayı köprüden geçti


@needs_model
def test_ai_process_sends_nothing_back_and_only_publishes_prediction():
    cbus, abus, clk = EventBus(LOG), EventBus(LOG), Clock()
    AnomalyDetectionAgent(abus, LOG, clock=clk)
    names = set(); orig = abus.publish
    abus.publish = lambda n, p=None: (names.add(n), orig(n, p))[1]
    path = os.path.join(tempfile.mkdtemp(), "a.sock")
    rx = AIEventReceiver(abus, path, LOG, tick_sec=0.01); fwd = AIEventForwarder(cbus, path, LOG)
    seen_on_controller = []
    for n in (ANOMALY_PREDICTION, "RECOVERY_REQUEST"):
        cbus.subscribe(n, seen_on_controller.append)
    scenario(lambda e, p: (cbus.publish(e, p), rx.poll_once()), clk)
    rx.close()
    assert seen_on_controller == []                              # Controller tarafına hiçbir şey dönmedi
    assert names - {PORT_METRICS, LINK_FAILURE, PORT_HEALTH_CHANGED, TIMER_TICK, LINK_UP} == {ANOMALY_PREDICTION}


def run_proc(args, env_extra=None):
    env = {**os.environ, **(env_extra or {})}
    return subprocess.Popen([str(PY), str(ROOT / "ai_service" / "run_ai_agent.py")] + args, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, env=env, cwd=str(ROOT))


@needs_model
def test_service_process_end_to_end_and_survives_controller_side_outage():
    d = tempfile.mkdtemp(); sock, log = os.path.join(d, "s.sock"), os.path.join(d, "p.jsonl")
    p = run_proc(["--socket", sock, "--log", log])
    try:
        for _ in range(100):
            if os.path.exists(sock): break
            time.sleep(0.1)
        assert os.path.exists(sock), "süreç başlamadı"
        cbus = EventBus(LOG); fwd = AIEventForwarder(cbus, sock, LOG)
        t0 = time.time()
        for i in range(59):
            cbus.publish(PORT_METRICS, metric(1 + i // 16, i % 16 + 1, 4.0, 400.0))
        time.sleep(max(0, 5.3 - (time.time() - t0)) + 1.5)       # pencere kapansın; süreç kendi tik'iyle kapatır
        assert fwd.sent == 59 and fwd.dropped == 0
        rows = [json.loads(l) for l in open(log)]
        assert rows and rows[0]["mode"] == "shadow" and rows[0]["advisory_only"]
        assert rows[0]["predicted_label"] in ("NORMAL", "LOAD", "CONGESTION", "FAILURE", "UNKNOWN")
    finally:
        p.send_signal(signal.SIGTERM)
        out, _ = p.communicate(timeout=10)
    assert p.returncode == 0 and "kapandı" in out
    assert not os.path.exists(sock)                             # soket temizlendi
    # AI süreci artık yok -> Controller tarafı sorunsuz atar
    for i in range(10):
        cbus.publish(PORT_METRICS, metric(1, i + 1, 1.0, 100.0))
    assert fwd.dropped == 10


@needs_model
def test_service_crash_does_not_affect_forwarder_side():
    d = tempfile.mkdtemp(); sock = os.path.join(d, "s.sock")
    p = run_proc(["--socket", sock, "--log", "off"])
    for _ in range(100):
        if os.path.exists(sock): break
        time.sleep(0.1)
    cbus = EventBus(LOG); fwd = AIEventForwarder(cbus, sock, LOG)
    cbus.publish(PORT_METRICS, metric(1, 1, 1.0, 1.0)); assert fwd.sent == 1
    p.kill(); p.communicate(timeout=10)                          # SIGKILL: bayat soket dosyası kalır
    for i in range(20):
        cbus.publish(PORT_METRICS, metric(1, i, 1.0, 1.0))      # istisna fırlatmamalı, engellememeli
    assert fwd.dropped == 20
    # yeniden başlatma bayat soketi devralır
    p2 = run_proc(["--socket", sock, "--log", "off"])
    try:
        time.sleep(3)
        assert p2.poll() is None
    finally:
        p2.send_signal(signal.SIGTERM); p2.communicate(timeout=10)


def test_service_exits_cleanly_with_bad_model():
    d = tempfile.mkdtemp(); bad = os.path.join(d, "m.joblib"); open(bad, "wb").write(b"bozuk")
    p = run_proc(["--socket", os.path.join(d, "s.sock"), "--model", bad, "--log", "off"])
    out, _ = p.communicate(timeout=30)
    assert p.returncode == 2 and not os.path.exists(os.path.join(d, "s.sock"))


@needs_model
def test_service_idle_cpu_is_negligible():
    d = tempfile.mkdtemp(); sock = os.path.join(d, "s.sock")
    p = run_proc(["--socket", sock, "--log", "off"])
    try:
        for _ in range(100):
            if os.path.exists(sock): break
            time.sleep(0.1)
        def cpu(pid):
            f = open("/proc/%d/stat" % pid).read().rsplit(")", 1)[1].split()
            return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")
        c0 = cpu(p.pid); time.sleep(4); used = cpu(p.pid) - c0
        assert used < 0.2, used                                  # boşta 4 sn'de < 0,2 sn CPU
    finally:
        p.send_signal(signal.SIGTERM); p.communicate(timeout=10)
