"""Aşama 10 ML testleri (çevrimdışı). Çalıştır: ml/.venv/bin/python -m pytest -q ml/tests"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd, pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("sklearn")
import common as c
from features import build_features
import train_eval as te

@pytest.fixture(scope="module")
def df(): return c.load()

def test_dataset_shape(df):
    assert len(df) == 441 and df[c.GROUP].nunique() == 23
    assert df[c.TARGET].value_counts().to_dict() == {"NORMAL": 280, "CONGESTION": 72, "LOAD": 53, "FAILURE": 36}

@pytest.mark.parametrize("kind", ["base", "temporal"])
def test_no_forbidden_columns_in_features(df, kind):
    X, feats = build_features(df, kind)
    for bad in c.EXCLUDED + c.CONSTANT_FEATURES:
        assert bad not in feats
    assert not any("label" in f or "experiment" in f or "window" in f for f in feats)
    assert np.isfinite(X.values).all() and len(X) == len(df)

def test_folds_group_disjoint_and_complete(df):
    seed, folds = c.find_valid_folds(df)
    seen = []
    for tr, te_ in folds:
        assert not (set(df.loc[tr, c.GROUP]) & set(df.loc[te_, c.GROUP]))
        assert set(df.loc[tr, c.TARGET]) == set(c.CLASSES) == set(df.loc[te_, c.TARGET])
        seen += list(te_)
    assert sorted(seen) == list(range(len(df)))  # her satır tam bir kez test

def test_temporal_features_are_causal(df):
    """Bir deneyin gelecekteki pencereleri değiştirilirse geçmiş satırların özellikleri değişmemeli."""
    X0, _ = build_features(df, "temporal")
    d2 = df.copy(); g = d2[c.GROUP].iloc[100]
    idx = d2.index[d2[c.GROUP] == g]; cut = idx[len(idx) // 2]
    later = [i for i in idx if i > cut]
    for col in ["sum_rx_mbps", "sum_tx_mbps", "max_port_throughput_mbps"]:
        d2.loc[later, col] = d2.loc[later, col] * 7 + 1
    X1, _ = build_features(d2, "temporal")
    pd.testing.assert_frame_equal(X0.loc[: cut], X1.loc[: cut])

def test_label_shuffle_gives_chance_level(df):
    rng = np.random.default_rng(0); g = df.groupby(c.GROUP)[c.TARGET].first()
    perm = dict(zip(g.index, rng.permutation(g.values)))
    d2 = df.copy(); d2[c.TARGET] = d2[c.GROUP].map(perm)
    X, _ = build_features(d2, "base")
    _, folds = c.find_valid_folds(d2)
    pred, _ = te.run_cv(d2, X, folds, "ET", te.models()["ExtraTrees"])
    assert te.metrics(d2[c.TARGET], pred)["balanced_accuracy"] < 0.45

def test_results_files_match_data(df):
    for fs in ("base", "temporal"):
        p = c.OUT / "reports" / fs / "results.json"
        if not p.exists(): pytest.skip("önce train_eval.py çalıştırın")
        r = json.load(open(p))
        for name, m in r["models"].items():
            cm = np.array(m["cv3_pooled"]["confusion_matrix"])
            assert cm.sum() == 441 and (cm.sum(axis=1) == [280, 53, 72, 36]).all()
            assert abs(np.trace(cm) / 441 - m["cv3_pooled"]["accuracy"]) < 1e-9
        assert r["models"]["Dummy(most_frequent)"]["cv3_pooled"]["balanced_accuracy"] == 0.25
        assert all(not f["group_overlap"] for f in r["folds"])

def test_preprocessing_inside_pipeline():
    lr = te.models()["LogisticRegression"]
    assert [s[0] for s in lr.steps][1].startswith("standardscaler")  # fold içinde, yalnızca eğitimde fit edilir


# ---- Aşama 10.4 (genişletilmiş özellikler) ----
from features_ext import load_ext, build_ext, EXT_FILE

@pytest.fixture(scope="module")
def dfx():
    if not EXT_FILE.exists(): pytest.skip("önce extract_port_features.py çalıştırın")
    return load_ext()

def test_ext_rows_identical_to_v3(dfx, df):
    assert (dfx[[c.GROUP, c.TIME, c.TARGET]].values == df[[c.GROUP, c.TIME, c.TARGET]].values).all()
    assert (dfx.n_ports_with_delta + dfx.n_delta_missing >= 0).all()
    assert (dfx.n_counter_reset == 0).all()

@pytest.mark.parametrize("kind", ["ext", "ext_temporal", "ext_confounded"])
def test_ext_features_no_forbidden(dfx, kind):
    X, feats = build_ext(dfx, kind)
    assert not any(k in f for f in feats for k in ("label", "experiment", "window", "event", "failure"))
    assert np.isfinite(X.values).all()

def test_confounded_set_is_diagnostic_only(dfx):
    assert "idle_tx_dropped_delta_sum" in build_ext(dfx, "ext_confounded")[1]
    for k in ("ext", "ext_temporal"):
        assert "idle_tx_dropped_delta_sum" not in build_ext(dfx, k)[1]

def test_ext_temporal_is_causal(dfx):
    X0, _ = build_ext(dfx, "ext_temporal")
    d2 = dfx.copy(); g = d2[c.GROUP].iloc[200]
    idx = list(d2.index[d2[c.GROUP] == g]); cut = idx[len(idx) // 2]
    for col in ["sum_pps", "sum_rx_mbps", "sum_tx_mbps", "max_port_throughput_mbps", "sum_rx_pps"]:
        d2.loc[[i for i in idx if i > cut], col] *= 5
    X1, _ = build_ext(d2, "ext_temporal")
    pd.testing.assert_frame_equal(X0.loc[:cut], X1.loc[:cut])
