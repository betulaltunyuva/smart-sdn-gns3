"""MonitoringAgent günlüğü kapalı/seyrek iken CatBoost SHADOW ajanı AYNI ölçümleri alıp AYNI tahminleri üretir (çevrimdışı; GNS3 yok).
Çalıştır: ml/.venv/bin/python -m pytest -q ml/tests/test_catboost_with_metric_log_off.py"""
import json, logging, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "ml"))
pytest.importorskip("catboost")
from agents import MonitoringAgent
from agents.anomaly_agent_v4 import AnomalyDetectionAgentV4, DEFAULT_V4_MODEL
from agents.anomaly_agent import ANOMALY_PREDICTION
from utils.event_bus import EventBus, PORT_STATS_UPDATE, PORT_STATUS_UPDATE, TIMER_TICK

MODEL = Path(DEFAULT_V4_MODEL)
pytestmark = pytest.mark.skipif(not (MODEL.exists() and MODEL.with_suffix(".meta.json").exists()), reason="model yok")
LOG = logging.getLogger("cbl")
T0 = 1796573000 // 5 * 5
PORTS = {}
for k, p in json.load(open(ROOT / "ml" / "topology_v4.json"))["ports"]:
    PORTS.setdefault(int(k, 16), []).append(p)


def run(mode):
    bus = EventBus(LOG)
    clk = [float(T0)]
    MonitoringAgent(bus, LOG, metric_log=mode)
    ag = AnomalyDetectionAgentV4(bus, LOG, model_path=str(MODEL), clock=lambda: clk[0])
    got = []; bus.subscribe(ANOMALY_PREDICTION, got.append)
    for d, ps in PORTS.items():
        bus.publish(PORT_STATUS_UPDATE, {"dpid": d, "ports": [{"port_no": p, "name": "e%d" % p, "link_up": True, "admin_up": True} for p in ps]})
    for i in range(20):
        clk[0] = T0 + 5 * i + 0.9
        for d, ps in PORTS.items():
            bus.publish(PORT_STATS_UPDATE, {"dpid": d, "timestamp": 5.0 * i, "ports": [
                {"port_no": p, "rx_bytes": 3000 * i * (p + 1), "tx_bytes": 2000 * i * (p + 1), "rx_packets": 30 * i * (p + 1),
                 "tx_packets": 20 * i * (p + 1), "rx_errors": 0, "tx_errors": 0, "rx_dropped": 0, "tx_dropped": 0,
                 "duration_sec": 5 * i, "duration_nsec": 0} for p in ps]})
        clk[0] = T0 + 5 * i + 5.1
        bus.publish(TIMER_TICK, {})
    return ag, got


def test_catboost_gets_same_inputs_and_makes_same_predictions_when_metric_log_is_off():
    ag_full, full = run("full")
    for mode in ("off", "summary", "sampled"):
        ag, got = run(mode)
        assert got, mode
        assert any(g["status"] == "ok" for g in got), "ısınmadan sonra tahmin gelmeli (%s)" % mode
        assert len(got) == len(full)
        for a, b in zip(full, got):
            assert (a["window_start_utc"], a["status"], a["reason"], a["predicted_label"]) == \
                   (b["window_start_utc"], b["status"], b["reason"], b["predicted_label"])
            assert a["probabilities"] == b["probabilities"]
        assert not [g for g in got if g["reason"] == "olcum_yok(5sn_icinde_yeterli_PORT_METRICS_alinmadi)"]   # yeni boşluk satırı yok
        assert all(g["advisory_only"] and g["mode"] == "shadow" for g in got)
