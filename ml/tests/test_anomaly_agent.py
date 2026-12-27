"""Aşama 10.5 testleri (çevrimdışı, sentetik; GNS3/Controller gerekmez).
Çalıştır: ml/.venv/bin/python -m pytest -q ml/tests"""
import csv, logging, sys
from pathlib import Path
import numpy as np, pandas as pd, pytest
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "ml"))
pytest.importorskip("sklearn")
import common as c
from features_ext import build_ext, load_ext, EXT_FILE
from realtime_features import WindowAggregator, FeatureBuilder, ACTIVE_MBPS
from agents.anomaly_agent import AnomalyDetectionAgent, ANOMALY_PREDICTION, DEFAULT_MODEL
from agents.monitoring_agent import MonitoringAgent
from agents.failure_agent import FailureDetectionAgent
from utils.event_bus import (EventBus, PORT_METRICS, PORT_STATS_UPDATE, PORT_STATUS_UPDATE, LINK_DOWN, LINK_UP,
                             LINK_FAILURE, PORT_HEALTH_CHANGED, TIMER_TICK, RECOVERY_REQUEST, TOPO_LINK_ADDED, TOPO_LINK_REMOVED)
from utils.ai_bridge import FORWARDED_EVENTS

LOG = logging.getLogger("t")

# ---------------- yardımcılar ----------------
class StubModel:
    classes_ = np.array(c.CLASSES)
    def __init__(self, proba): self.proba = proba
    def predict_proba(self, X): return np.array([self.proba] * len(X))

def bundle(proba, feature_set="ext_temporal", thr=0.7):
    df = pd.DataFrame({c.GROUP: ["live"], c.TIME: ["2026-01-01T00:00:00Z"], **{k: [0.0] for k in
        c.BASE_FEATURES + ["sum_pps", "max_pps", "sum_rx_pps", "sum_tx_pps"]}})
    _, feats = build_ext(df, feature_set)
    return {"model": StubModel(proba), "classes": c.CLASSES, "features": feats, "feature_set": feature_set,
            "unknown_threshold": thr, "n_train": 1}

def metric(dpid, port, mbps=0.0, pps=0.0, link_up=1):
    return {"dpid": dpid, "port_no": port, "link_up": link_up, "admin_up": 1, "rx_mbps": mbps, "tx_mbps": mbps,
            "throughput_mbps": 2 * mbps, "rx_pps": pps, "tx_pps": pps, "packet_rate": 2 * pps}

class Clock:
    t = 1_800_000_000.0
    def __call__(self): return self.t

def feed_window(bus, clk, mbps=0.0, n_ports=59):
    """Bir 5 sn'lik pencere için tüm portların metriğini yayınlar, sonra saati ilerletir."""
    for i in range(n_ports):
        bus.publish(PORT_METRICS, metric(1 + i // 16, i % 16 + 1, mbps, mbps * 100))
    clk.t += 5

def make_agent(proba, thr=0.7):
    bus, clk = EventBus(LOG), Clock(); clk.t = 1_800_000_000.0
    agent = AnomalyDetectionAgent(bus, LOG, model_bundle=bundle(proba, thr=thr), clock=clk)
    got = []; bus.subscribe(ANOMALY_PREDICTION, got.append)
    return bus, clk, agent, got

# ---------------- pencereleme ----------------
def test_window_closes_and_low_port_window_dropped():
    bus, clk, agent, got = make_agent([0.9, 0.03, 0.03, 0.04])
    feed_window(bus, clk, 0.0)                    # pencere 1 (59 port) -> bir sonraki örnekle kapanır
    feed_window(bus, clk, 0.0, n_ports=10)        # pencere 2: <50 port -> atılır
    feed_window(bus, clk, 0.0)
    bus.publish(TIMER_TICK, {"now": 0})
    assert len(got) == 2 and agent.aggregator.dropped_low_ports == 1

def test_active_port_rule_matches_training_definition():
    agg = WindowAggregator(); t = 1_800_000_000.0
    for i in range(59):
        agg.add(metric(1, i + 1, mbps=0.15 if i < 3 else 0.0), t)   # throughput 0.30 > 0.2
    row = agg.close(t + 5)[0]
    assert row["active_port_count"] == 3 and ACTIVE_MBPS == 0.2

# ---------------- UNKNOWN, güven, FAILURE ayrımı ----------------
def test_low_confidence_gives_unknown():
    bus, clk, agent, got = make_agent([0.40, 0.30, 0.20, 0.10], thr=0.7)
    feed_window(bus, clk); feed_window(bus, clk)
    assert got[0]["predicted_label"] == "UNKNOWN" and got[0]["model_label"] == "NORMAL"
    assert abs(sum(got[0]["probabilities"].values()) - 1) < 1e-9

def test_high_confidence_label_passes():
    bus, clk, agent, got = make_agent([0.05, 0.05, 0.85, 0.05])
    feed_window(bus, clk); feed_window(bus, clk)
    assert got[0]["predicted_label"] == "CONGESTION" and got[0]["assessment"] == "CONGESTION"

def test_model_failure_without_rule_confirmation_is_only_suspected():
    bus, clk, agent, got = make_agent([0.02, 0.02, 0.02, 0.94])
    feed_window(bus, clk); feed_window(bus, clk)
    p = got[0]
    assert p["predicted_label"] == "FAILURE" and p["assessment"] == "FAILURE_SUSPECTED_UNCONFIRMED"
    assert p["rule_confirmed_failure"] is False and p["model_agrees_with_rule"] is False

def test_rule_confirmed_failure_tracked_separately_and_cleared():
    bus, clk, agent, got = make_agent([0.9, 0.03, 0.03, 0.04])   # model NORMAL diyor
    link = {"src_dpid": 1, "src_port": 3, "dst_dpid": 2, "dst_port": 4}
    bus.publish(LINK_FAILURE, link)
    feed_window(bus, clk); feed_window(bus, clk)
    assert got[0]["assessment"] == "FAILURE_CONFIRMED" and got[0]["model_label"] == "NORMAL"
    assert got[0]["model_agrees_with_rule"] is False            # anlaşmazlık görünür kalır
    bus.publish(LINK_UP, link)
    feed_window(bus, clk)
    assert got[-1]["assessment"] == "NORMAL" and got[-1]["rule_confirmed_failure"] is False
    # PORT_HEALTH_CHANGED yolu
    bus.publish(PORT_HEALTH_CHANGED, {"dpid": 1, "port_no": 3, "new_state": "FAILED"}); assert agent.rule_confirmed_failure()
    bus.publish(PORT_HEALTH_CHANGED, {"dpid": 1, "port_no": 3, "new_state": "HEALTHY"}); assert not agent.rule_confirmed_failure()

def test_failure_flag_clears_when_controller_restarts_during_failure():
    """Controller arıza sürerken yeniden başlarsa yeni FailureDetectionAgent HEALTHY yayınlamaz; LINK_UP yeterli olmalı."""
    ai_bus, clk, agent, got = make_agent([0.9, 0.03, 0.03, 0.04])
    link = {"src_dpid": 1, "src_port": 1, "dst_dpid": 2, "dst_port": 1}
    def new_controller():                                        # köprünün ilettiği olaylarla ayrı Controller süreci
        b = EventBus(LOG); MonitoringAgent(b, LOG); FailureDetectionAgent(b, LOG)
        for ev in FORWARDED_EVENTS: b.subscribe(ev, lambda p, ev=ev: ai_bus.publish(ev, p))
        for d in (1, 2): b.publish(PORT_METRICS, metric(d, 1))
        return b
    old = new_controller(); old.publish(TOPO_LINK_ADDED, link); old.publish(TOPO_LINK_REMOVED, link)
    assert agent.rule_confirmed_failure()
    new = new_controller()
    assert agent.rule_confirmed_failure()                        # link gelmeden temizlenmez
    new.publish(TOPO_LINK_ADDED, link)
    assert not agent.rule_confirmed_failure()

def test_link_up_does_not_clear_other_failed_ports():
    bus, clk, agent, got = make_agent([0.9, 0.03, 0.03, 0.04])
    for port in (1, 9): bus.publish(PORT_HEALTH_CHANGED, {"dpid": 1, "port_no": port, "new_state": "FAILED"})
    bus.publish(LINK_UP, {"src_dpid": 1, "src_port": 1, "dst_dpid": 2, "dst_port": 1})
    assert agent.rule_confirmed_failure()                        # 1:9 hâlâ arızalı

# ---------------- yalıtım / güvenlik ----------------
def test_agent_is_observer_only_no_routing_events():
    bus, clk, agent, got = make_agent([0.05, 0.05, 0.05, 0.85])
    seen = []
    for ev in (RECOVERY_REQUEST, LINK_FAILURE, LINK_DOWN, PORT_HEALTH_CHANGED):
        bus.subscribe(ev, lambda p, ev=ev: seen.append(ev))
    feed_window(bus, clk); feed_window(bus, clk)
    assert seen == [] and got                                    # yalnızca ANOMALY_PREDICTION yayınlandı

def test_model_exception_does_not_propagate():
    class Boom(StubModel):
        def predict_proba(self, X): raise RuntimeError("x")
    b = bundle([1, 0, 0, 0]); b["model"] = Boom([1, 0, 0, 0])
    bus, clk = EventBus(LOG), Clock()
    agent = AnomalyDetectionAgent(bus, LOG, model_bundle=b, clock=clk)
    feed_window(bus, clk); feed_window(bus, clk)                # exception yutulur
    assert agent.errors >= 1 and agent.last_prediction is None

def test_missing_model_disables_agent_gracefully(tmp_path):
    bus = EventBus(LOG)
    agent = AnomalyDetectionAgent(bus, LOG, model_path=str(tmp_path / "yok.joblib"))
    assert agent.enabled is False
    assert bus.publish(PORT_METRICS, metric(1, 1)) == 0         # abone yok -> hiçbir etkisi yok

def test_feature_mismatch_refuses_to_predict():
    b = bundle([1, 0, 0, 0]); b["features"] = b["features"][:-1]
    bus, clk = EventBus(LOG), Clock()
    agent = AnomalyDetectionAgent(bus, LOG, model_bundle=b, clock=clk)
    feed_window(bus, clk); feed_window(bus, clk)
    assert agent.last_prediction is None and agent.errors >= 1

def test_agent_source_has_no_experiment_or_label_inputs():
    src = (ROOT / "agents" / "anomaly_agent.py").read_text()
    exe = "\n".join(l for l in src.splitlines() if not l.strip().startswith(("#", '"""')))
    assert "experiment_id" not in exe.replace('"live"', "") and "annotations" not in exe

# ---------------- gerçek model + Monitoring/Failure zinciri (sentetik sayaçlar) ----------------
@pytest.mark.skipif(not Path(DEFAULT_MODEL).exists(), reason="önce train_final.py çalıştırın")
def test_real_model_with_monitoring_chain_synthetic_traffic():
    bus, clk = EventBus(LOG), Clock()
    mon = MonitoringAgent(bus, LOG); FailureDetectionAgent(bus, LOG)
    agent = AnomalyDetectionAgent(bus, LOG, clock=clk); assert agent.enabled
    got = []; bus.subscribe(ANOMALY_PREDICTION, got.append)
    ports = [{"port_no": p, "name": "eth%d" % p, "link_up": True, "admin_up": True} for p in range(1, 16)]
    for dpid in (1, 2, 3, 4): bus.publish(PORT_STATUS_UPDATE, {"dpid": dpid, "ports": ports})
    cnt = {}
    for step in range(14):                                        # boşta ağ: sayaçlar çok yavaş artar
        for dpid in (1, 2, 3, 4):
            stats = []
            for p in range(1, 16):
                k = (dpid, p); cnt[k] = cnt.get(k, 0) + (1 if p == 1 else 0)
                stats.append({"port_no": p, "rx_bytes": 100 * cnt[k], "tx_bytes": 100 * cnt[k], "rx_packets": cnt[k],
                              "tx_packets": cnt[k], "rx_errors": 0, "tx_errors": 0, "rx_dropped": 0, "tx_dropped": 0,
                              "duration_sec": step * 5, "duration_nsec": 0})
            bus.publish(PORT_STATS_UPDATE, {"dpid": dpid, "timestamp": step * 5.0, "ports": stats})
        clk.t += 5
        bus.publish(TIMER_TICK, {"now": step * 5.0})
    assert len(got) >= 5
    assert all(set(p["probabilities"]) == set(c.CLASSES) for p in got)
    assert all(p["port_count"] >= 50 for p in got)
    assert {p["assessment"] for p in got} <= {"NORMAL", "LOAD", "CONGESTION", "UNKNOWN", "FAILURE_SUSPECTED_UNCONFIRMED"}

# ---------------- eğitim / gerçek zaman özellik uyumu (ham kayıt yeniden oynatma) ----------------
CSV_TO_METRIC = {"rx_mbps": "rx_mbps", "tx_mbps": "tx_mbps", "throughput_mbps": "throughput_mbps",
                 "rx_pps": "rx_pps", "tx_pps": "tx_pps", "packet_rate_pps": "packet_rate"}

@pytest.mark.parametrize("exp", ["v3_cong_manual_20261201_t2", "v3_fail_manual_20261201_t4", "v3_load_t1", "v3_normal_t1"])
def test_replay_parity_with_training_features(exp):
    import extract_port_features as e
    if not EXT_FILE.exists() or exp not in e.SRC or not e.SRC[exp].exists(): pytest.skip("yerel ham kayıtlar yok")
    df = load_ext(); X_off, feats = build_ext(df, "ext_temporal")
    off = pd.concat([df[[c.GROUP, c.TIME]], X_off], axis=1); off = off[off[c.GROUP] == exp].set_index(c.TIME)
    ws = sorted(int(e.ts(w)) for w in df.loc[df[c.GROUP] == exp, c.TIME])
    rows = e.load_port_rows(exp, e.SRC[exp], ws[0] - 30, ws[-1] + 10)
    agg, fb = WindowAggregator(), FeatureBuilder("ext_temporal"); online = {}
    for t, r in sorted(rows, key=lambda x: x[0]):
        m = {"dpid": r["dpid"], "port_no": r["port_no"], "link_up": int(r["link_up"]), "admin_up": int(r["admin_up"]),
             **{v: float(r[k]) for k, v in CSV_TO_METRIC.items()}}
        for w in agg.add(m, t):
            X, f = fb.build(w); online[w["window_start_utc"]] = X.iloc[0]
    checked = 0
    for w, off_row in off.iterrows():
        prev = [pd.Timestamp(w) - pd.Timedelta(seconds=5 * k) for k in (1, 2, 3)]
        if not all(p.strftime("%Y-%m-%dT%H:%M:%SZ") in off.index for p in prev): continue   # geçmiş eğitimde de tam olsun
        assert w in online, w
        a, b = online[w][feats].astype(float).values, off_row[feats].astype(float).values
        assert np.allclose(a, b, rtol=1e-5, atol=1e-6), (exp, w, [(f, x, y) for f, x, y in zip(feats, a, b) if abs(x - y) > 1e-6 + 1e-5 * abs(y)])
        checked += 1
    assert checked >= 3
