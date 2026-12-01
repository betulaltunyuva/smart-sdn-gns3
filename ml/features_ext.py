"""Aşama 10.4 - genişletilmiş özellik kümeleri (ml/data/stage9_v3_ext_features.csv).

ext            : base + paket hızı özellikleri (23/23 deneyde mevcut, aynı pencere)
ext_temporal   : temporal + paket hızı zamansal özellikleri (yalnızca geçmiş)
ext_confounded : ext_temporal + boşta-port tx_dropped farkı. YALNIZCA TANI AMAÇLI: bu sayaç
                 oturuma bağlı bir artefakt olduğundan model olarak kullanılmaz.
Kullanılmayanlar (neden): aktif-port rx/tx_dropped ve *_errors (23/23 deneyde sabit 0),
e2e RTT/kayıp (23 deneyin 7'sinde zaman damgalı; CONGESTION/FAILURE yok), Controller olayları
(zaman damgasız, 23 deneyin 9'unda).
"""
import numpy as np, pandas as pd
import common as c
from features import build_features

EXT_FILE = c.OUT / "data" / "stage9_v3_ext_features.csv"
PPS = ["sum_pps", "max_pps", "sum_rx_pps", "sum_tx_pps"]


def load_ext():
    ext = pd.read_csv(EXT_FILE)
    base = c.load()
    new = [k for k in ext.columns if k not in base.columns or k in (c.GROUP, c.TIME)]
    m = base.merge(ext[new], on=[c.GROUP, c.TIME], how="left", validate="1:1")
    assert len(m) == len(base) == 441 and m[PPS].notna().all().all()
    # v3 CSV ile birebir aynı satır sırası/etiketleri
    assert (m[[c.GROUP, c.TIME, c.TARGET]].values == base[[c.GROUP, c.TIME, c.TARGET]].values).all()
    return m


def build_ext(df, kind):
    if kind in ("ext", "ext_temporal", "ext_confounded"):
        Xb, fb = build_features(df, "temporal" if kind != "ext" else "base")
        X = Xb.copy()
        X["sum_pps"] = df["sum_pps"].values; X["max_pps"] = df["max_pps"].values
        X["sum_rx_pps"] = df["sum_rx_pps"].values; X["sum_tx_pps"] = df["sum_tx_pps"].values
        # ortalama paket boyutu (bayt): boşken tanımsız -> 0 (eksik bilgi uydurulmaz, bilgisizlik)
        pkt = (df["sum_rx_mbps"].values * 1e6 / 8) / np.where(df["sum_rx_pps"].values > 0, df["sum_rx_pps"].values, np.nan)
        X["mean_pkt_bytes"] = np.nan_to_num(pkt, nan=0.0, posinf=0.0)
        if kind != "ext":
            g = df.groupby(c.GROUP)["sum_pps"]
            X["sum_pps_delta"] = (df["sum_pps"] - g.shift(1)).fillna(0.0).values
            X["sum_pps_roll_mean3"] = g.transform(lambda s: s.rolling(3, min_periods=1).mean()).values
            X["sum_pps_roll_std3"] = g.transform(lambda s: s.rolling(3, min_periods=2).std()).fillna(0.0).values
        if kind == "ext_confounded":
            X["idle_tx_dropped_delta_sum"] = df["idle_tx_dropped_delta_sum"].fillna(0.0).values
        return X.reset_index(drop=True), list(X.columns)
    return build_features(df, kind)
