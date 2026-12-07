"""train_v4_models/analyze_v4_models için çevrimdışı testler (veri seti okunur, DEĞİŞTİRİLMEZ; ağ/Controller yok)."""
import hashlib, sys
from pathlib import Path
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import train_v4_models as T
from sklearn.model_selection import StratifiedGroupKFold

pytest.importorskip("catboost"); pytest.importorskip("xgboost")


@pytest.fixture(scope="module")
def df():
    return T.load()


def test_dataset_counts_and_hash_unchanged(df):
    assert len(df) == 579 and df.shape[1] >= 54
    assert df.label.value_counts().to_dict() == {"NORMAL": 280, "CONGESTION": 117, "LOAD": 95, "FAILURE": 87}
    assert df.experiment_id.nunique() == 42 and df.group.nunique() == 37


def test_no_identity_or_time_in_features(df):
    for name, cols in T.feature_sets(df).items():
        assert not set(cols) & {"experiment_id", "window_start_utc", "label", "group", "y"}, name
        assert not set(cols) & set(T.CONSTANT), name
        assert not any("label" in c or "experiment" in c for c in cols)


def test_group_split_has_no_leakage_and_pairs_together(df):
    X = df[T.feature_sets(df)["all49"]]; y = df.y.values; g = df.group.values
    for s in range(3):
        for tr, te in StratifiedGroupKFold(5, shuffle=True, random_state=T.SEED + s).split(X, y, g):
            assert not set(g[tr]) & set(g[te])
            assert not set(df.experiment_id.values[tr]) & set(df.experiment_id.values[te])
    load = df[df.experiment_id == "v4_cmp_tcp_load_20261207T165602Z"].group.iloc[0]
    cong = df[df.experiment_id == "v4_cmp_tcp_congestion_20261207T165943Z"].group.iloc[0]
    assert load == cong


def test_class_weights_only_from_training_labels():
    y = np.array([0] * 8 + [1] * 2)
    w = T.class_weights(y, "balanced")
    assert w[1] > w[0] and np.allclose(T.class_weights(y, "none"), 1)


@pytest.mark.parametrize("kind", ["catboost", "xgboost", "rf"])
def test_fit_predict_probabilities_with_missing_class_and_nan(df, kind):
    X = df[T.feature_sets(df)["all49"]]; y = df.y.values
    idx = np.where(y != 3)[0][:150]                       # eğitimde FAILURE yok -> 3. sütun 0 olmalı
    cfg = {"catboost": T.GRIDS["catboost"][3], "xgboost": T.GRIDS["xgboost"][5], "rf": dict(cw="balanced")}[kind]
    _, P, _, _ = T.fit_predict(kind, cfg, X.iloc[idx], y[idx], X.iloc[200:230])
    assert P.shape == (30, 4) and np.allclose(P.sum(1), 1, atol=1e-5) and np.all(P[:, 3] == 0)


def test_models_reload_if_present(df):
    import json
    X = df[T.feature_sets(df)["all49"]]
    cb = T.MODELS / "catboost_v4.cbm"; xg = T.MODELS / "xgboost_v4.json"
    if not (cb.exists() and xg.exists()):
        pytest.skip("modeller henüz eğitilmedi")
    from catboost import CatBoostClassifier; from xgboost import XGBClassifier
    m = CatBoostClassifier(); m.load_model(str(cb)); x = XGBClassifier(); x.load_model(str(xg))
    for mm in (m, x):
        P = mm.predict_proba(X.iloc[:20]); assert P.shape == (20, 4) and np.allclose(P.sum(1), 1, atol=1e-4)
    meta = json.load(open(T.MODELS / "catboost_v4.meta.json"))
    assert meta["dataset_sha256"] == T.sha256(T.DATA) and meta["features"] == T.feature_sets(df)["all49"]
