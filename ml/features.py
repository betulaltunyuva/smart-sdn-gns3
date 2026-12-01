"""Özellik kümeleri. 'temporal': yalnızca GEÇMİŞ pencerelere bakan (nedensel) özellikler;
gerçek zamanda önceki 5 sn'lik ağ gözlemleri tutularak hesaplanabilir. Hedef/etiket/deney kimliği kullanılmaz."""
import numpy as np, pandas as pd
import common as c

def build_features(df, kind="base"):
    X = df[c.BASE_FEATURES].copy()
    if kind == "base":
        return X.reset_index(drop=True), list(X.columns)
    t = pd.to_datetime(df[c.TIME])
    g = df.groupby(c.GROUP)
    new = {}
    for col in ["sum_rx_mbps", "sum_tx_mbps", "max_port_throughput_mbps"]:
        prev = g[col].shift(1)
        gap = g[c.TIME].transform(lambda s: pd.to_datetime(s).diff().dt.total_seconds().shift(0))
        # önceki pencere en fazla 5 sn öncesindeyse fark, değilse 0 (bilinmiyor = değişim yok)
        d = (df[col] - prev).where(gap == 5, 0.0).fillna(0.0)
        new[f"{col}_delta"] = d
        # son 3 pencerenin (mevcut dahil, yalnızca geçmiş) hareketli ortalama/std'si
        new[f"{col}_roll_mean3"] = g[col].transform(lambda s: s.rolling(3, min_periods=1).mean())
        new[f"{col}_roll_std3"] = g[col].transform(lambda s: s.rolling(3, min_periods=2).std()).fillna(0.0)
    # trafiğin ani düşüşü: önceki pencerenin ortalamasına oranla (gerçek zamanda elde edilebilir)
    prevmax = g["sum_rx_mbps"].transform(lambda s: s.shift(1).rolling(3, min_periods=1).max())
    new["sum_rx_drop_ratio"] = (1 - df["sum_rx_mbps"] / prevmax.where(prevmax > 1e-9)).fillna(0.0).clip(-1, 1)
    X = pd.concat([X, pd.DataFrame(new)], axis=1)
    return X.reset_index(drop=True), list(X.columns)
