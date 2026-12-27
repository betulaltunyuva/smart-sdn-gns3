"""Aşama 10 - v4 özelliklerinin gerçek zamanlı üretilebilirliği ve nedenselliği (çevrimdışı; GNS3/Controller gerekmez).
Çalıştır: ml/.venv/bin/python -m pytest -q ml/tests/test_streaming_v4_features.py"""
import json, logging, sys, os, io
from pathlib import Path
import numpy as np, pandas as pd, pytest
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "ml")); sys.path.insert(0, str(ROOT / "tests"))
import build_v4_features as B
from streaming_v4_features import StreamingV4Features, load_topology, PAYLOAD_KEYS
from synth_ring import SynthRing
from utils.event_bus import EventBus, PORT_METRICS, TIMER_TICK
from utils.link_telemetry import LinkTelemetry

B0 = 1796573000 // 5 * 5          # 5 sn'ye hizalı başlangıç


def stream(ring, n, mutate_after=None, rng=None):
    """SynthRing -> (zaman, payload) listesi; her döngü bir kovaya düşer (örnek zamanı kova içinde +0,9)."""
    out = []
    for i in range(n):
        for m in ring.step():
            if mutate_after is not None and i >= mutate_after:
                m = dict(m, rx_pps=m["rx_pps"] + rng.random() * 3, rx_packets=m["rx_packets"] + int(rng.random() * 50))
            out.append((B0 + 5 * i + 0.9, m))
    return out


def run_stream(samples):
    s = StreamingV4Features()
    res = {}
    for t, m in samples:
        for b, f in s.add(m, t):
            res[b] = f
    return res


def offline_from(samples, order):
    rows = []
    for t, m in samples:
        r = {k: m.get(k) for k in PAYLOAD_KEYS}
        r.update({"_t": t, "_b": int(t // 5 * 5), "_k": ("%016x" % m["dpid"])[-4:], "port_no": m["port_no"], "isl_port": np.nan})
        rows.append(r)
    df = pd.DataFrame(rows)
    for c in ("link_up", "admin_up"):
        df[c] = df[c].astype(float)
    last = df.sort_values("_t").groupby(["_b", "_k", "port_no"], sort=False).tail(1)
    return B.frame_to_panel(last, order)


def same(a, b):
    return (pd.isna(a) and pd.isna(b)) or abs(a - b) <= 1e-9 * max(1.0, abs(b))


def test_topology_file_matches_training_constants():
    order, t = load_topology()
    assert order == [tuple(p) for p in sorted(order)]
    assert {tuple(map(tuple, l)) for l in t["links"]} == {tuple(l) for l in B.LINKS}
    assert {tuple(p) for p in t["isl_ports"]} == B.ISL and len(order) == 59


def test_streaming_equals_offline_core_on_synthetic_ring_with_failure():
    order, _ = load_topology()
    samples = stream(SynthRing(dead_from_cycle=14, dead_link=0), 30)
    live = run_stream(samples)
    panel = offline_from(samples, order)
    assert len(live) == 29                                   # son kova henüz kapanmadı (b+5 <= now olmadan kapanmaz)
    for b, f in live.items():
        off = B.window_features(panel, b, order)
        assert set(off) == set(f) and all(same(f[k], off[k]) for k in off), b


def test_features_are_causal_future_changes_do_not_affect_past():
    order, _ = load_topology()
    base = stream(SynthRing(dead_from_cycle=14), 30)
    rng = np.random.default_rng(0)
    alt = stream(SynthRing(dead_from_cycle=14), 30, mutate_after=20, rng=rng)       # 20. döngüden sonra FARKLI gelecek
    a, b = run_stream(base), run_stream(alt)
    cut = B0 + 5 * 20
    for k in a:
        if k < cut:                                          # gelecek verisi değişse de geçmiş pencere özellikleri aynı
            assert all(same(a[k][n], b[k][n]) for n in a[k]), k


def test_no_label_or_experiment_inputs_exist():
    """Özellik çekirdeği yalnızca panel + zaman alır; etiket/deney kimliği/olay parametresi yoktur."""
    import inspect
    assert list(inspect.signature(B.window_features).parameters) == ["panel", "b", "order"]
    assert set(PAYLOAD_KEYS) <= {"rx_packets", "tx_packets", "rx_bytes_per_sec", "tx_bytes_per_sec", "rx_pps", "tx_pps", "rx_mbps",
                                 "tx_mbps", "link_up", "admin_up"}


def test_key_failure_features_zero_on_normal_positive_on_failure():
    live = run_stream(stream(SynthRing(dead_from_cycle=14, dead_link=0), 30))
    normal = [f for b, f in live.items() if b < B0 + 5 * 14]
    fail = [f for b, f in live.items() if b >= B0 + 5 * 15]
    assert all(f["link_mismatch_ratio_max"] == 0 for f in normal)
    assert all(f["link_mismatch_ratio_max"] > 0.05 and f["isl_rx_pps_min"] == 0 for f in fail)
    u = [f["link_unreceived_pkts_15s_max"] for b, f in live.items() if b >= B0 + 5 * 18]
    assert all(x >= 6 for x in u) and all(np.isnan(f["link_unreceived_pkts_15s_max"]) for b, f in live.items() if b < B0 + 5 * 3)
    # normalde 0 (NaN değil): sayaç geçmişi varsa
    assert all(f["link_unreceived_pkts_15s_max"] == 0 for b, f in live.items() if B0 + 5 * 3 <= b < B0 + 5 * 14)


def test_link_telemetry_matches_window_features_for_the_two_key_features():
    """Telemetri (kayıt) ile özellik çekirdeği (eğitim) aynı değerleri üretir: iki özelliğin tanımı tutarlı."""
    import tempfile
    ring = SynthRing(dead_from_cycle=10, dead_link=2)
    samples = stream(ring, 22)
    live = run_stream(samples)
    now = [0.0]
    tmp = tempfile.mkdtemp()
    ev = EventBus()
    links = [{"src_dpid": int(a[0], 16), "src_port": a[1], "dst_dpid": int(b[0], 16), "dst_port": b[1]} for a, b in ring.links]
    lt = LinkTelemetry(ev, os.path.join(tmp, "l.jsonl"), lambda: links, experiment_id="x", logger=logging.getLogger("x"),
                       clock=lambda: now[0], monotonic=lambda: now[0] - 1796000000.0)
    by_cycle = {}
    for t, m in samples:
        now[0] = t
        ev.publish(PORT_METRICS, m)
        i = int((t - B0) // 5)
        by_cycle.setdefault(i, 0)
        by_cycle[i] += 1
        if by_cycle[i] == len(ring.ports):
            now[0] = t + 0.5
            ev.publish(TIMER_TICK, {})
            now[0] = t
    lt.close()
    recs = [json.loads(l) for l in open(os.path.join(tmp, "l.jsonl"))]
    per = {}
    for r in recs:
        per.setdefault(int((r["t_epoch"] - B0) // 5), []).append(r)
    checked = 0
    for b, f in live.items():
        i = (b - B0) // 5
        rs = per.get(i)
        if not rs:
            continue
        rat = max(r["mismatch_ratio"] for r in rs)
        assert abs(rat - f["link_mismatch_ratio_max"]) < 1e-3, (i, rat, f["link_mismatch_ratio_max"])
        un = [r["unreceived_pkts_15s"] for r in rs]
        if not np.isnan(f["link_unreceived_pkts_15s_max"]) and None not in un:
            assert max(un) == f["link_unreceived_pkts_15s_max"], (i, un)
            checked += 1
    assert checked >= 15


# ---------------- gerçek kayıtlarla eşleşme (yerel ham dosyalar yoksa atlanır) ----------------
def _real(exp, until_utc):
    p = B.SRC[exp]
    if not os.path.exists(p):
        pytest.skip("ham port CSV yerelde yok: %s" % p)
    raw = B.read_raw(p, [exp]).copy()
    raw["_t"] = B.epoch(raw["timestamp_utc"])
    raw = raw[raw["_t"] <= pd.Timestamp(until_utc).timestamp()].sort_values("_t", kind="stable")
    samples = []
    for r in raw.to_dict("records"):
        m = {k: (None if pd.isna(r[k]) else r[k]) for k in PAYLOAD_KEYS}
        m.update(dpid=int(r["dpid"]), port_no=int(r["port_no"]))
        samples.append((r["_t"], m))
    return samples


@pytest.mark.parametrize("exp,until", [("v4_fail_t3", "2026-12-06T16:28:50Z"), ("v3_normal_t1", "2026-12-01T09:53:30Z"),
                                        ("v4_pair01", "2026-12-06T16:09:00Z")])
def test_streaming_reproduces_stored_features_on_real_experiments(exp, until):
    csv = ROOT / "datasets" / "stage10_ag_duzeyi_v4_ozellikli_aday.csv"
    if not csv.exists(): pytest.skip("yerel aday CSV yok (depoda izlenmiyor)")
    f = pd.read_csv(csv)
    rows = f[f.experiment_id == exp]
    live = run_stream(_real(exp, until))
    feats = list(f.columns[13:])
    n = bad = 0
    for _, r in rows.iterrows():
        b = int(pd.Timestamp(r.window_start_utc).timestamp())
        if b not in live:
            continue                                         # pencere 'until' sonrasında kalmış olabilir
        n += 1
        for k in feats:
            if not same(live[b][k], r[k]) and abs(live[b][k] - r[k]) > 1e-5 * max(1, abs(r[k])):
                bad += 1
    assert n >= 5 and bad == 0, (exp, n, bad)
