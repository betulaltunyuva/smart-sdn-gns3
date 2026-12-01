"""Aşama 10.1 - ortak veri yükleme, özellik tanımı ve grup bazlı fold üretimi."""
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "datasets" / "stage9_ag_duzeyi_v3.csv"
OUT = Path(__file__).resolve().parent
SEED = 42
CLASSES = ["NORMAL", "LOAD", "CONGESTION", "FAILURE"]
GROUP, TARGET, TIME = "experiment_id", "label", "window_start_utc"
# Model girdisi OLMAYANLAR: kimlik/zaman/hedef. Senaryo adı deney kimliğinde saklıdır.
EXCLUDED = [GROUP, TARGET, TIME]
# port_count ve switch_count tüm satırlarda sabittir (59 / 4): bilgi taşımaz, dışarıda.
BASE_FEATURES = ["active_port_count", "sum_rx_mbps", "sum_tx_mbps", "max_rx_mbps",
                 "max_tx_mbps", "max_port_throughput_mbps",
                 "link_down_port_count", "admin_down_port_count"]
CONSTANT_FEATURES = ["port_count", "switch_count"]


def load():
    df = pd.read_csv(DATA)
    assert list(df.columns)[:3] == [GROUP, TIME, TARGET]
    assert df[BASE_FEATURES].notna().all().all() and np.isfinite(df[BASE_FEATURES]).all().all()
    assert set(df[TARGET]) == set(CLASSES)
    # her deneyin tek etiketi olmalı (grup = tek sınıf)
    assert (df.groupby(GROUP)[TARGET].nunique() == 1).all()
    return df.sort_values([GROUP, TIME]).reset_index(drop=True)


def make_folds(df, n_splits=3, seed=SEED):
    """StratifiedGroupKFold; (train_idx, test_idx) listesi. Her katmanda tüm sınıflar
    hem eğitimde hem testte yoksa ValueError atar."""
    sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    folds = list(sgkf.split(df, df[TARGET], df[GROUP]))
    for k, (tr, te) in enumerate(folds):
        check_fold(df, tr, te, k)
    return folds


def check_fold(df, tr, te, k="?"):
    g_tr, g_te = set(df.loc[tr, GROUP]), set(df.loc[te, GROUP])
    if g_tr & g_te:
        raise ValueError(f"fold {k}: grup sızıntısı {g_tr & g_te}")
    for name, idx in (("eğitim", tr), ("test", te)):
        miss = set(CLASSES) - set(df.loc[idx, TARGET])
        if miss:
            raise ValueError(f"fold {k}: {name} kümesinde sınıf eksik {miss}")


def find_valid_folds(df, n_splits=3, seeds=range(0, 200)):
    """SEED ile geçerli fold bulunamazsa ilk geçerli tohumu döndürür (seed, folds)."""
    for s in [SEED] + [x for x in seeds if x != SEED]:
        try:
            return s, make_folds(df, n_splits, s)
        except ValueError:
            continue
    raise RuntimeError("geçerli grup bazlı fold bulunamadı")
