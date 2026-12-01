"""Aşama 10.5 - PORT_METRICS akışından, eğitimdekiyle AYNI özellikleri üreten gerçek zamanlı toplayıcı.

Eğitim ile birebir uyum iki mekanizmayla sağlanır:
  1. Pencere toplamları (ağ düzeyi, 5 sn UTC, pencerede port başına SON örnek) offline kodla aynı tanımları kullanır;
     `active_port_count` = throughput_mbps > 0,2 olan port (v3 CSV'nin 441 satırında %100 yeniden üretildi).
  2. Zamansal özellikler `features_ext.build_ext` ile (eğitimde kullanılan AYNI fonksiyon) hesaplanır; son pencerenin
     satırı alınır. Yalnızca geçmiş pencereler kullanılır (nedensel); deney adı/etiket kullanılmaz.
"""
import collections
from datetime import datetime, timezone
import pandas as pd
import common as c
from features_ext import build_ext

ACTIVE_MBPS = 0.2
WINDOW_SEC = 5
MIN_PORTS = 50          # eğitim veri setindeki en az port koşulu
HISTORY_ROWS = 4        # shift(1)+rolling(3) için yeterli geçmiş
RESET_GAP_SEC = 60      # bundan uzun kesintide geçmiş sıfırlanır (eğitimde en uzun boşluk 30 sn)
_RATE_KEYS = ("rx_mbps", "tx_mbps", "throughput_mbps", "rx_pps", "tx_pps", "packet_rate")


def _iso(w):
    return datetime.fromtimestamp(w, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class WindowAggregator(object):
    def __init__(self, min_ports=MIN_PORTS):
        self.min_ports = min_ports
        self._open = collections.OrderedDict()   # bucket_start -> {(dpid,port): metrics}
        self.dropped_low_ports = 0

    def add(self, metrics, t_utc):
        """Bir PORT_METRICS örneğini t_utc (epoch sn) zamanıyla ekler; kapanan pencereleri döner."""
        if any(metrics.get(k) is None for k in _RATE_KEYS):
            return self.close(t_utc)             # hız hesaplanamayan örnek atlanır (uydurma yok)
        b = int(t_utc // WINDOW_SEC * WINDOW_SEC)
        self._open.setdefault(b, {})[(metrics["dpid"], metrics["port_no"])] = metrics
        return self.close(t_utc)

    def close(self, now_utc):
        """start+5 <= now olan pencereleri kapatır (sırayla) ve tamamlanmış pencere satırlarını döner."""
        out = []
        for b in sorted(k for k in self._open if k + WINDOW_SEC <= now_utc):
            ports = list(self._open.pop(b).values())
            if len(ports) < self.min_ports:
                self.dropped_low_ports += 1
                continue
            out.append(self._aggregate(b, ports))
        return out

    @staticmethod
    def _aggregate(b, ports):
        f = lambda k: [float(p[k]) for p in ports]
        thr = f("throughput_mbps")
        return {c.GROUP: "live", c.TIME: _iso(b), "port_count": len(ports),
                "switch_count": len({p["dpid"] for p in ports}),
                "active_port_count": sum(x > ACTIVE_MBPS for x in thr),
                "sum_rx_mbps": sum(f("rx_mbps")), "sum_tx_mbps": sum(f("tx_mbps")),
                "max_rx_mbps": max(f("rx_mbps")), "max_tx_mbps": max(f("tx_mbps")),
                "max_port_throughput_mbps": max(thr),
                # port durumu: bilinmiyorsa (None) down sayılmaz; eğitimdeki CSV'de de bilinen değerler vardı
                "link_down_port_count": sum(p.get("link_up") in (0, False) for p in ports),
                "admin_down_port_count": sum(p.get("admin_up") in (0, False) for p in ports),
                "sum_pps": sum(f("packet_rate")), "max_pps": max(f("packet_rate")),
                "sum_rx_pps": sum(f("rx_pps")), "sum_tx_pps": sum(f("tx_pps"))}


class FeatureBuilder(object):
    """Pencere satırlarından model girdi vektörü üretir (geçmiş = önceki pencereler)."""

    def __init__(self, feature_set="ext_temporal"):
        self.feature_set = feature_set
        self._hist = collections.deque(maxlen=HISTORY_ROWS)

    def reset(self):
        self._hist.clear()

    def build(self, row):
        if self._hist:
            gap = (datetime.strptime(row[c.TIME], "%Y-%m-%dT%H:%M:%SZ") -
                   datetime.strptime(self._hist[-1][c.TIME], "%Y-%m-%dT%H:%M:%SZ")).total_seconds()
            if gap > RESET_GAP_SEC:
                self._hist.clear()
        self._hist.append(row)
        df = pd.DataFrame(list(self._hist))
        X, feats = build_ext(df, self.feature_set)
        return X.iloc[[-1]], feats
