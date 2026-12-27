"""Aşama 10.6 testleri - SHADOW entegrasyon (çevrimdışı, sentetik; GNS3/Controller gerekmez).
Çalıştır: ml/.venv/bin/python -m pytest -q ml/tests"""
import json, logging, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "ml")); sys.path.insert(0, str(Path(__file__).parent))
pytest.importorskip("sklearn")
from test_anomaly_agent import bundle, metric, Clock, feed_window, LOG
from agents.anomaly_agent import AnomalyDetectionAgent, ANOMALY_PREDICTION, DEFAULT_MODEL
from agents.failure_agent import FailureDetectionAgent
from agents.monitoring_agent import MonitoringAgent
from utils.event_bus import EventBus, PORT_METRICS, LINK_DOWN, LINK_UP, LINK_FAILURE, TIMER_TICK, TOPO_LINK_ADDED

ENV = {"SDN_AI_AGENT": "shadow", "SDN_AI_LOG": "off"}
# RF modeli .gitignore kapsamındadır; temiz klonda yoktur (yeniden üretim: ml/.venv/bin/python ml/train_final.py)
needs_model = pytest.mark.skipif(not Path(DEFAULT_MODEL).exists(), reason="RF modeli yok: ml/train_final.py çalıştırın")


def recorder(bus):
    seen = []
    orig = bus.publish
    def pub(name, payload=None):
        seen.append((name, json.dumps(payload, sort_keys=True, default=str)))
        return orig(name, payload)
    bus.publish = pub
    return seen


@needs_model
def test_from_env_loads_real_model_and_predicts():
    bus, clk = EventBus(LOG), Clock()
    a = AnomalyDetectionAgent.from_env(bus, LOG, environ=ENV, clock=clk)
    assert a.enabled and a.mode == "shadow" and a.model_info["feature_set"] == "ext_temporal"
    got = []; bus.subscribe(ANOMALY_PREDICTION, got.append)
    for _ in range(4):
        feed_window(bus, clk, 0.0)
    bus.publish(TIMER_TICK, {})
    assert len(got) >= 3
    p = got[-1]
    assert p["predicted_label"] in ("NORMAL", "LOAD", "CONGESTION", "FAILURE", "UNKNOWN")
    assert 0 <= p["confidence"] <= 1 and abs(sum(p["probabilities"].values()) - 1) < 1e-6
    assert p["mode"] == "shadow" and p["advisory_only"] is True
    assert p["predicted_at_utc"].endswith("Z") and p["window_start_utc"].endswith("Z") and p["inference_ms"] >= 0
    assert a.status()["predictions"] == len(got)


@needs_model
def test_prediction_jsonl_log_written(tmp_path):
    bus, clk = EventBus(LOG), Clock()
    lp = tmp_path / "sub" / "ai.jsonl"
    AnomalyDetectionAgent.from_env(bus, LOG, environ={"SDN_AI_AGENT": "1", "SDN_AI_LOG": str(lp)}, clock=clk)
    for _ in range(3):
        feed_window(bus, clk, 0.0)
    rows = [json.loads(l) for l in lp.read_text().splitlines()]
    assert rows and {"confidence", "predicted_at_utc", "window_start_utc", "assessment"} <= set(rows[0])


@needs_model
def test_unwritable_log_does_not_stop_predictions(tmp_path):
    bad = tmp_path / "dosya"; bad.write_text("x")          # üst yol dosya -> makedirs/open hata verir
    bus, clk = EventBus(LOG), Clock()
    a = AnomalyDetectionAgent.from_env(bus, LOG, environ={"SDN_AI_AGENT": "shadow", "SDN_AI_LOG": str(bad / "x.jsonl")}, clock=clk)
    got = []; bus.subscribe(ANOMALY_PREDICTION, got.append)
    for _ in range(3):
        feed_window(bus, clk, 0.0)
    assert got and a.log_errors >= 1 and a.errors == 0


def test_corrupt_model_file_disables_agent(tmp_path):
    bad = tmp_path / "m.joblib"; bad.write_bytes(b"not a model")
    bus = EventBus(LOG)
    a = AnomalyDetectionAgent.from_env(bus, LOG, environ={**ENV, "SDN_AI_MODEL": str(bad)})
    assert a.enabled is False and not bus._subscribers


@needs_model
def test_existing_agents_behave_identically_with_ai_enabled():
    """Monitoring+Failure olay akışı AI açıkken/kapalıyken (ANOMALY_PREDICTION hariç) birebir aynı."""
    def run(with_ai):
        bus, clk = EventBus(LOG), Clock(); seen = recorder(bus)
        MonitoringAgent(bus, LOG); FailureDetectionAgent(bus, LOG)
        if with_ai:
            AnomalyDetectionAgent.from_env(bus, LOG, environ=ENV, clock=clk)
        link = {"src_dpid": 1, "src_port": 1, "dst_dpid": 2, "dst_port": 1}
        bus.publish(TOPO_LINK_ADDED, link)
        for _ in range(3):
            feed_window(bus, clk, 5.0)
        bus.publish(LINK_DOWN, dict(link))
        for _ in range(2):
            feed_window(bus, clk, 5.0)
        bus.publish(LINK_UP, dict(link)); bus.publish(TIMER_TICK, {"now": 1})
        return [(n, p) for n, p in seen if n != ANOMALY_PREDICTION]
    base, ai = run(False), run(True)
    assert base == ai and any(n == LINK_FAILURE for n, _ in base)


@needs_model
def test_shadow_agent_publishes_only_anomaly_prediction():
    bus, clk = EventBus(LOG), Clock(); seen = recorder(bus)
    AnomalyDetectionAgent.from_env(bus, LOG, environ=ENV, clock=clk)
    for _ in range(4):
        feed_window(bus, clk, 3.0)
    bus.publish(LINK_FAILURE, {"src_dpid": 1, "dst_dpid": 2})
    feed_window(bus, clk, 0.0); feed_window(bus, clk, 0.0)
    ai_events = {n for n, _ in seen if n not in (PORT_METRICS, LINK_FAILURE)}
    assert ai_events == {ANOMALY_PREDICTION}


@needs_model
def test_failure_validation_logic_with_real_model():
    bus, clk = EventBus(LOG), Clock()
    a = AnomalyDetectionAgent.from_env(bus, LOG, environ=ENV, clock=clk)
    for _ in range(3):
        feed_window(bus, clk, 0.0)
    assert a.last_prediction["rule_confirmed_failure"] is False
    assert a.last_prediction["assessment"] != "FAILURE_CONFIRMED"
    bus.publish(LINK_FAILURE, {"src_dpid": 1, "dst_dpid": 2})      # Failure Agent onayı
    feed_window(bus, clk, 0.0); feed_window(bus, clk, 0.0)
    assert a.last_prediction["assessment"] == "FAILURE_CONFIRMED"
    bus.publish(LINK_UP, {"src_dpid": 1, "dst_dpid": 2})
    feed_window(bus, clk, 0.0); feed_window(bus, clk, 0.0)
    assert a.last_prediction["rule_confirmed_failure"] is False


@needs_model
def test_subscriber_error_on_prediction_does_not_stop_agent_or_others():
    bus, clk = EventBus(LOG), Clock()
    a = AnomalyDetectionAgent.from_env(bus, LOG, environ=ENV, clock=clk)
    def boom(_): raise RuntimeError("abone hatası")
    good = []; bus.subscribe(ANOMALY_PREDICTION, boom); bus.subscribe(ANOMALY_PREDICTION, good.append)
    for _ in range(4):
        feed_window(bus, clk, 0.0)
    assert len(good) >= 3 and a.enabled


@needs_model
def test_default_model_exists_locally():
    assert Path(DEFAULT_MODEL).exists(), "model yok: ml/.venv/bin/python ml/train_final.py"
