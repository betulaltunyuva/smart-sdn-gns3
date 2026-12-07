"""Canlı sürekliliği: eksik 5 sn'lik kovaların görünürlüğü, geçmiş boşluğu nedeni, gecikmeli pencere tanısı, SHADOW güvenliği.
GNS3/Docker/Controller GEREKMEZ.  Çalıştır: ml/.venv/bin/python -m pytest -q ml/tests/test_live_continuity_v4.py"""
import logging, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "ml")); sys.path.insert(0, str(ROOT / "tests"))
pytest.importorskip("catboost")
from live_v4_features import LiveV4Features, load_meta, GAP_REASON
from agents.anomaly_agent_v4 import AnomalyDetectionAgentV4, DEFAULT_V4_MODEL
from agents.anomaly_agent import ANOMALY_PREDICTION
from synth_ring import SynthRing
from utils.event_bus import EventBus, PORT_METRICS, RECOVERY_REQUEST, TIMER_TICK

LOG = logging.getLogger("t4c")
MODEL = Path(DEFAULT_V4_MODEL); META = MODEL.with_suffix(".meta.json")
pytestmark = pytest.mark.skipif(not (MODEL.exists() and META.exists()), reason="catboost_v4 modeli yok")
B0 = 1796573000 // 5 * 5


class Clock:
    t = float(B0)
    def __call__(self): return self.t


def stream(live, n, skip=(), ring=None, drop_ports_at=()):
    """n pencere; skip: hiç ölçüm gelmeyen pencere indeksleri (sayaçlar yine ilerler = gerçek duraklama)."""
    ring = ring or SynthRing(traffic_pkts=400, pkt_bytes=1000); out = []
    for i in range(n):
        ms = ring.step()
        if i in skip: continue
        if i in drop_ports_at: ms = ms[:-20]
        for m in ms: out += live.add(m, B0 + 5 * i + 0.9)
        out += live.close(B0 + 5 * i + 5.1)
    return out


def make_agent():
    bus, clk = EventBus(LOG), Clock(); got = []
    ag = AnomalyDetectionAgentV4(bus, LOG, model_path=str(MODEL), clock=clk)
    bus.subscribe(ANOMALY_PREDICTION, got.append)
    return bus, clk, ag, got


def feed(ag, clk, n, skip=(), ring=None, last_tick=True):
    ring = ring or SynthRing(traffic_pkts=400, pkt_bytes=1000)
    for i in range(n):
        ms = ring.step()
        if i in skip: continue
        for m in ms:
            clk.t = B0 + 5 * i + 0.9; ag.bus.publish(PORT_METRICS, m)
        if i == n - 1 and not last_tick: break
        clk.t = B0 + 5 * i + 5.1; ag.bus.publish(TIMER_TICK, {})


def test_continuous_stream_has_no_gap_rows_and_only_initial_warmup():
    rows = stream(LiveV4Features(load_meta(str(META))["features"]), 24)
    assert rows and not [r for r in rows if r["reason"] == GAP_REASON]
    un = [r for r in rows if r["status"] != "ok"]
    assert un and all("ısınma" in r["reason"] for r in un)          # yalnız oturum başı ısınma
    assert len(un) == 6 and all(r["status"] == "ok" for r in rows[6:])


def test_missing_bucket_is_visible_and_history_reason_is_gap_not_warmup():
    live = LiveV4Features(load_meta(str(META))["features"])
    rows = stream(live, 30, skip={14})
    gap = [r for r in rows if r["reason"] == GAP_REASON]
    assert [r["bucket"] for r in gap] == [B0 + 5 * 14] and live.missing_buckets == 1
    assert gap[0]["features"] is None and gap[0]["status"] == "unavailable"       # uydurma yok
    after = [r for r in rows if r["bucket"] > B0 + 5 * 14]
    first_ok = next(r for r in after if r["status"] == "ok")
    # eğitimdeki geriye bakış 6 pencere: boşluktan sonra tam 6 pencere unavailable, 7.'si tahmin
    assert first_ok["bucket"] == B0 + 5 * 14 + 5 * 7
    bad = [r for r in after if r["bucket"] < first_ok["bucket"]]
    assert len(bad) == 6 and all(r["reason"].startswith("gecmis_penceresi_yetersiz(veri_boslugu:eksik=") for r in bad)
    assert all(r["features"] is None for r in bad)


def test_low_port_window_is_reported_not_silently_lost():
    rows = stream(LiveV4Features(load_meta(str(META))["features"]), 24, drop_ports_at={12})
    assert [r["bucket"] for r in rows if r["reason"] == GAP_REASON] == [B0 + 5 * 12]


def test_agent_never_calls_model_without_features_and_marks_gaps():
    bus, clk, ag, got = make_agent(); calls = []
    real = ag.model.predict_proba
    ag.model.predict_proba = lambda x: (calls.append(1), real(x))[1]
    feed(ag, clk, 30, skip={14})
    ok = [g for g in got if g["status"] == "ok"]
    assert len(calls) == len(ok) and ok
    for g in got:
        assert g["advisory_only"] is True and g["mode"] == "shadow"
        if g["status"] != "ok": assert g["predicted_label"] == "UNKNOWN" and g["probabilities"] is None and g["confidence"] is None
    assert [g["window_start_utc"] for g in got if g["reason"] == GAP_REASON]


def test_late_window_is_flagged_with_emission_delay_and_warning(caplog):
    bus, clk, ag, got = make_agent()
    feed(ag, clk, 12, last_tick=False)
    # 9 sn'lik süreç/VM duraklaması: pencere 11'i kapatan tick 9 sn geç gelir
    n0 = len(got); clk.t = B0 + 5 * 11 + 5.1 + 9.0
    with caplog.at_level(logging.WARNING, logger="t4c"):
        bus.publish(TIMER_TICK, {})
    late = got[n0:]
    assert late and late[-1]["emission_delay_s"] >= 9.0 and late[-1]["status"] in ("ok", "unavailable")
    assert any("GECIKMELI_PENCERE" in r.getMessage() for r in caplog.records)
    normal = [g for g in got[:n0] if g["emission_delay_s"] is not None]
    assert normal and max(g["emission_delay_s"] for g in normal) < 1.5


def test_shadow_safety_no_routing_or_recovery_events_with_gaps():
    bus, clk, ag, got = make_agent(); seen = []
    for ev in (RECOVERY_REQUEST, "ROUTING_REQUEST", "FLOW_INSTALL"): bus.subscribe(ev, lambda p, ev=ev: seen.append(ev))
    feed(ag, clk, 30, skip={14, 22})
    assert not seen and got
