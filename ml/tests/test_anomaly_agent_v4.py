"""CatBoost v4 SHADOW ajanı ve canlı özellik üreticisi - çevrimdışı testler (GNS3/Docker/Controller GEREKMEZ).
Çalıştır: ml/.venv/bin/python -m pytest -q ml/tests/test_anomaly_agent_v4.py"""
import json, logging, os, sys
from pathlib import Path
import numpy as np, pandas as pd, pytest
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "ml")); sys.path.insert(0, str(ROOT / "tests"))
pytest.importorskip("catboost")
import build_v4_features as B
from live_v4_features import LiveV4Features, load_meta, BASE8
from streaming_v4_features import PAYLOAD_KEYS
from agents.anomaly_agent_v4 import AnomalyDetectionAgentV4, DEFAULT_V4_MODEL
from agents.anomaly_agent import ANOMALY_PREDICTION
from synth_ring import SynthRing
from utils.event_bus import EventBus, PORT_METRICS, RECOVERY_REQUEST, TIMER_TICK

LOG = logging.getLogger("t4")
MODEL = Path(DEFAULT_V4_MODEL); META = MODEL.with_suffix(".meta.json")
DATA = ROOT / "datasets" / "stage10_ag_duzeyi_v4_batch4_ozellikli_aday.csv"
pytestmark = pytest.mark.skipif(not (MODEL.exists() and META.exists()), reason="catboost_v4 modeli yok")
B0 = 1796573000 // 5 * 5


class Clock:
    t = float(B0)
    def __call__(self): return self.t


def meta(): return load_meta(str(META))


def run_ring(agent_or_live, clk, n, ring=None, drop_ports=0):
    ring = ring or SynthRing(traffic_pkts=400, pkt_bytes=1000)
    out = []
    for i in range(n):
        ms = ring.step()
        if drop_ports: ms = ms[:-drop_ports]
        for m in ms:
            clk.t = B0 + 5 * i + 0.9
            out.append(m)
            if hasattr(agent_or_live, "add"): agent_or_live.add(m, clk.t)
            else: agent_or_live.bus.publish(PORT_METRICS, m)
        clk.t = B0 + 5 * i + 5.1
        if hasattr(agent_or_live, "bus"): agent_or_live.bus.publish(TIMER_TICK, {})
    return out


def make_agent(**kw):
    bus, clk = EventBus(LOG), Clock(); clk.t = float(B0)
    ag = AnomalyDetectionAgentV4(bus, LOG, model_path=str(MODEL), clock=clk, **kw)
    got = []; bus.subscribe(ANOMALY_PREDICTION, got.append)
    return bus, clk, ag, got


# ---- model / şema ----
def test_real_model_loads_and_schema_matches_meta():
    bus, clk, ag, _ = make_agent()
    m = meta()
    assert ag.enabled and ag.features == m["features"] and len(ag.features) == 49 == m["n_features"]
    assert list(ag.model.feature_names_) == m["features"] and ag.classes == m["classes_order"]
    assert not {"experiment_id", "window_start_utc", "label", "group"} & set(ag.features)


def test_real_model_predicts_on_dataset_rows_same_as_direct_catboost():
    from catboost import CatBoostClassifier
    df = pd.read_csv(DATA); feats = meta()["features"]
    X = df[feats].iloc[::40]
    m = CatBoostClassifier(); m.load_model(str(MODEL))
    P = m.predict_proba(X)
    assert P.shape == (len(X), 4) and np.allclose(P.sum(1), 1, atol=1e-5)
    bus, clk, ag, got = make_agent()
    row = {"window_start_utc": "2026-12-06T17:00:00Z", "status": "ok", "reason": "", "history_complete": True,
           "features": dict(zip(feats, X.iloc[0].tolist()))}
    pred = ag._predict(row)
    assert pred["status"] == "ok" and abs(sum(pred["probabilities"].values()) - 1) < 1e-6
    assert np.allclose([pred["probabilities"][c] for c in ag.classes], P[0], atol=1e-9)


# ---- eğitim == canlı özellik tutarlılığı (gerçek ham kayıtlar; yoksa atlanır) ----
@pytest.mark.parametrize("exp", ["v4_fail_new_t2", "v4_cmp_tcp_congestion_20261207T165943Z", "v4_div_fail_ovs2_ovs4_t1", "v4_load_20261206T171713Z"])
def test_live_features_equal_training_features_on_real_raw(exp):
    p = ROOT / "datasets" / "manual_runs" / "_raw" / ("%s_port.csv" % exp)
    if not p.exists():
        pytest.skip("ham port CSV yerelde yok")
    ds = pd.read_csv(DATA); rows = ds[ds.experiment_id == exp]; order = meta()["features"]
    raw = pd.read_csv(p); raw["_t"] = B.epoch(raw["timestamp_utc"]); raw = raw.sort_values("_t", kind="stable")
    live, res = LiveV4Features(order), {}
    for r in raw.to_dict("records"):
        m = {k: (None if (k not in r or pd.isna(r[k])) else r[k]) for k in PAYLOAD_KEYS}
        m["throughput_mbps"] = None if pd.isna(r["throughput_mbps"]) else r["throughput_mbps"]
        m["packet_rate"] = None if pd.isna(r["packet_rate_pps"]) else r["packet_rate_pps"]
        m.update(dpid=int(r["dpid"]), port_no=int(r["port_no"]))
        for o in live.add(m, r["_t"]): res[o["window_start_utc"]] = o
    for o in live.close(raw["_t"].max() + 10): res[o["window_start_utc"]] = o
    n = bad = 0
    for _, r in rows.iterrows():
        o = res[r.window_start_utc]; f = o["features"] or o["partial_features"]
        n += 1
        for k in order:
            a, b = f[k], r[k]
            if not ((pd.isna(a) and pd.isna(b)) or abs(a - b) <= 1e-6 * max(1, abs(b))): bad += 1
    assert n >= 3 and bad == 0, (exp, n, bad)


# ---- causal / sıra ----
def test_live_features_are_causal_and_ordered():
    order = meta()["features"]; clk = Clock()
    a = LiveV4Features(order); b = LiveV4Features(order)
    ra, rb = [], []
    ring_a, ring_b = SynthRing(traffic_pkts=400, pkt_bytes=1000), SynthRing(traffic_pkts=400, pkt_bytes=1000)
    for i in range(14):
        for m in ring_a.step():
            ra += a.add(m, B0 + 5 * i + 0.9)
        for m in ring_b.step():
            if i >= 12: m = dict(m, rx_pps=m["rx_pps"] * 3, rx_mbps=m["rx_mbps"] * 3)   # GELECEK pencereler farklı
            rb += b.add(m, B0 + 5 * i + 0.9)
    k = {r["window_start_utc"]: r for r in ra}
    common = [r for r in rb if r["window_start_utc"] in k and r["bucket"] < B0 + 5 * 12]
    assert common
    for r in common:
        fa, fb = k[r["window_start_utc"]]["features"], r["features"]
        assert (fa is None) == (fb is None)
        if fa: assert list(fa) == order and all(fa[x] == fb[x] or (np.isnan(fa[x]) and np.isnan(fb[x])) for x in order)


# ---- ajan davranışı ----
def test_warmup_is_unavailable_not_invented_then_predictions_follow():
    bus, clk, ag, got = make_agent()
    run_ring(ag, clk, 20)
    assert got, "tahmin yok"
    assert got[0]["status"] == "unavailable" and got[0]["predicted_label"] == "UNKNOWN" and got[0]["probabilities"] is None
    assert any(g["status"] == "ok" for g in got), "ısınmadan sonra tahmin gelmeli"
    for g in got:
        assert g["advisory_only"] is True and g["mode"] == "shadow" and g["model"] == "catboost_v4"
        if g["status"] == "ok": assert set(g["probabilities"]) == set(ag.classes)


def test_too_few_ports_gives_unavailable_never_a_prediction():
    bus, clk, ag, got = make_agent()
    run_ring(ag, clk, 12, drop_ports=20)
    assert not [g for g in got if g["status"] == "ok"]


def test_nan_base_feature_gives_unavailable():
    live = LiveV4Features(meta()["features"]); ring = SynthRing(traffic_pkts=400, pkt_bytes=1000); out = []
    for i in range(10):
        for j, m in enumerate(ring.step()):
            if j == 0: m = dict(m, rx_mbps=None)           # tek port hız alanı eksik -> o port atlanır (59->58 port, hâlâ >=50)
            out += live.add(m, B0 + 5 * i + 0.9)
    assert out and all(o["status"] in ("ok", "unavailable") for o in out)
    assert all(o["features"] is None or all(np.isfinite(v) or k in __import__("live_v4_features").HISTORY_FEATURES
                                            for k, v in o["features"].items()) for o in out)


def test_model_exception_does_not_propagate_and_no_fake_prediction():
    class Boom:
        feature_names_ = meta()["features"]; n_features_in_ = 49
        def predict_proba(self, X): raise RuntimeError("boom")
    bus, clk = EventBus(LOG), Clock()
    ag = AnomalyDetectionAgentV4(bus, LOG, model_path=str(MODEL), clock=clk, model_obj=Boom(), meta=meta())
    got = []; bus.subscribe(ANOMALY_PREDICTION, got.append)
    run_ring(ag, clk, 20)
    assert ag.errors >= 1 and not [g for g in got if g["status"] == "ok"]


@pytest.mark.parametrize("mutate", ["reorder", "drop", "classes"])
def test_schema_mismatch_disables_agent_and_produces_no_prediction(mutate):
    from catboost import CatBoostClassifier
    m = meta(); real = CatBoostClassifier(); real.load_model(str(MODEL))
    if mutate == "reorder": m["features"] = m["features"][1:] + m["features"][:1]
    elif mutate == "drop": m["features"] = m["features"][:-1]; m["n_features"] = 48
    else: m["classes_order"] = ["LOAD", "NORMAL", "CONGESTION", "FAILURE"]
    bus, clk = EventBus(LOG), Clock()
    ag = AnomalyDetectionAgentV4(bus, LOG, model_path=str(MODEL), clock=clk, model_obj=real, meta=m)
    got = []; bus.subscribe(ANOMALY_PREDICTION, got.append)
    run_ring(ag, clk, 15)
    assert not ag.enabled and not got


def test_missing_model_file_disables_gracefully(tmp_path):
    bus = EventBus(LOG)
    ag = AnomalyDetectionAgentV4(bus, LOG, model_path=str(tmp_path / "yok.cbm"), clock=Clock())
    assert not ag.enabled


def test_observer_only_no_routing_or_recovery_events_and_jsonl_written(tmp_path):
    bus, clk = EventBus(LOG), Clock(); seen = []
    for ev in (RECOVERY_REQUEST, "ROUTING_REQUEST", "FLOW_INSTALL"): bus.subscribe(ev, lambda p, ev=ev: seen.append(ev))
    lp = tmp_path / "p.jsonl"
    ag = AnomalyDetectionAgentV4(bus, LOG, model_path=str(MODEL), clock=clk, log_path=str(lp))
    run_ring(ag, clk, 20)
    assert not seen and lp.exists()
    recs = [json.loads(l) for l in lp.read_text().splitlines()]
    assert recs and all(r["advisory_only"] for r in recs) and any(r["status"] == "ok" for r in recs)


def test_default_behaviour_unchanged_controller_and_default_agent_do_not_use_v4():
    for rel in ("controller/sdn_controller.py", "agents/anomaly_agent.py", "agents/routing_agent.py", "agents/recovery_agent.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "anomaly_agent_v4" not in src and "live_v4_features" not in src, rel
    run = (ROOT / "ai_service" / "run_ai_agent.py").read_text(encoding="utf-8")
    assert '"SDN_AI_MODEL_KIND") or "rf"' in run
    import ai_service.run_ai_agent as r
    with pytest.raises(RuntimeError):
        r.build(model_kind="nope")


def test_agent_source_has_no_experiment_or_label_inputs():
    src = (ROOT / "agents" / "anomaly_agent_v4.py").read_text(encoding="utf-8")
    code = "\n".join(l for l in src.splitlines() if not l.strip().startswith("#"))
    for bad in ("experiment_id", "annotations", "labeled"):
        assert bad not in code
