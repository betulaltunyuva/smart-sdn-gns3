"""Aşama 11 hazırlığı - 49 özellikli v4 modelinin (CatBoost/XGBoost) GERÇEK ZAMANLI özellik üreticisi.

Controller/AI Agent'a BAĞLI DEĞİLDİR; yalnızca PORT_METRICS yüklerini alır. Eğitimdeki tanımlarla aynı üç kaynağı birleştirir:
  * 8 temel özellik : ml/realtime_features.WindowAggregator (v3/v4 aday veri setindeki tanımlar; aynı pencere/MIN_PORTS kuralı)
  * 41 yeni özellik : ml/streaming_v4_features.StreamingV4Features -> build_v4_features.window_features (eğitimle AYNI çekirdek)
Kurallar: yalnızca GEÇMİŞ pencereler; eksik geçmiş NaN kalır (uydurma yok); özellik sırası modelin meta dosyasındaki sıradır.
Çıktı satırı: {"window_start_utc", "bucket", "features": {sıralı 49} | None, "status": ok|unavailable, "reason", "history_complete"}
  - status=unavailable: iki üreticiden biri pencereyi kapatamadı (ör. <50 port) veya bir özellik NaN/sonsuz.
"""
import json
import math
import os
import sys

_ML = os.path.dirname(os.path.abspath(__file__))
if _ML not in sys.path:
    sys.path.insert(0, _ML)
import numpy as np
from realtime_features import WindowAggregator, _iso
from streaming_v4_features import StreamingV4Features
import build_v4_features as B

BASE8 = ["active_port_count", "sum_rx_mbps", "sum_tx_mbps", "max_rx_mbps", "max_tx_mbps", "max_port_throughput_mbps",
         "link_down_port_count", "admin_down_port_count"]
HISTORY_FEATURES = ["sum_pps_ratio_ref", "rx_mbps_ratio_ref", "rx_mbps_cv6", "link_shift_l1", "link_drop_max", "link_rise_max",
                    "n_links_dropped", "stalled_active_ports_15s", "isl_rx_silent_ports_15s", "link_unreceived_pkts_15s_sum",
                    "link_unreceived_pkts_15s_max", "isl_rx_pkts_15s_min"]
_W = 5
KEEP = 24     # eşleşmeyi bekleyen en çok pencere (bellek sınırı)
HIST_BUCKETS = 6          # eğitimdeki en uzun geriye bakış (build_v4_features.HIST); eksik kova => geçmiş özellikleri NaN
GAP_REASON = "olcum_yok(5sn_icinde_yeterli_PORT_METRICS_alinmadi)"


def load_meta(path):
    meta = json.load(open(path, encoding="utf-8"))
    feats = meta["features"]
    if len(feats) != meta.get("n_features", len(feats)):
        raise ValueError("meta n_features ile özellik listesi uyuşmuyor")
    return meta


class LiveV4Features(object):
    def __init__(self, feature_order, min_ports=50):
        self.order = list(feature_order)
        self._base = WindowAggregator(min_ports=min_ports)
        self._v4 = StreamingV4Features(min_ports=min_ports)
        self._pend_base, self._pend_v4 = {}, {}
        self.unavailable = 0
        # Görünürlük (özellik değerlerini ETKİLEMEZ): hangi kovalar için v4 verisi geldi, son çıkan kova, eksik kova sayısı.
        self._v4_seen = set()
        self._first_b = self._last_b = None
        self.missing_buckets = 0

    def add(self, m, t_utc):
        for r in self._base.add(m, t_utc):
            self._pend_base[int(_epoch(r["window_start_utc"]))] = r
        for b, f in self._v4.add(m, t_utc):
            self._pend_v4[b] = f
        return self._emit()

    def close(self, now_utc):
        for r in self._base.close(now_utc):
            self._pend_base[int(_epoch(r["window_start_utc"]))] = r
        for b, f in self._v4.close(now_utc):
            self._pend_v4[b] = f
        return self._emit()

    def _emit(self):
        out = []
        # iki üretici de pencereyi kapatmış olmalı (kapatma kuralları aynı: b+5 <= now)
        for b in sorted(set(self._pend_base) | set(self._pend_v4)):
            rb, rv = self._pend_base.pop(b, None), self._pend_v4.pop(b, None)
            # Kova boşlukları: iki pencere arasında hiç (yeterli) ölçüm gelmemiş 5 sn'lik kovalar sessizce kaybolmasın.
            # Yalnızca "unavailable" satırı üretilir; özellik/tahmin UYDURULMAZ.
            if self._last_b is not None and b - self._last_b > _W:
                for mb in range(int(self._last_b) + _W, int(b), _W):
                    self.unavailable += 1
                    self.missing_buckets += 1
                    out.append(self._row(mb, None, GAP_REASON, False))
            if self._first_b is None:
                self._first_b = b
            self._last_b = b if self._last_b is None else max(self._last_b, b)
            if rv is not None:
                self._v4_seen.add(b)
                for old in [k for k in self._v4_seen if k < b - _W * (HIST_BUCKETS + 6)]:
                    self._v4_seen.discard(old)
            if rb is None or rv is None:
                self.unavailable += 1
                out.append(self._row(b, None, "base_veya_v4_penceresi_yok(port<50 ya da hız alanı eksik)", False))
                continue
            vals = {k: float(rb[k]) for k in BASE8}
            vals.update({k: float(v) for k, v in rv.items()})
            lacking = [k for k in self.order if k not in vals]
            if lacking:                       # şema uyuşmazlığı: sessizce yanlış tahmin yok
                raise ValueError("canlı üreticinin üretemediği özellikler: %s" % lacking[:5])
            feats = {k: vals[k] for k in self.order}
            hist_ok = all(not math.isnan(feats[k]) for k in HISTORY_FEATURES if k in feats)
            bad = [k for k, v in feats.items() if (math.isnan(v) or math.isinf(v)) and k not in HISTORY_FEATURES]
            if bad:
                self.unavailable += 1
                out.append(self._row(b, None, "temel_ozellik_NaN_veya_sonsuz:%s" % ",".join(bad[:4]), hist_ok))
            elif not hist_ok:
                self.unavailable += 1
                out.append(self._row(b, None, self._history_reason(b), False, partial=feats))
            else:
                out.append(self._row(b, feats, "", True))
        return out

    def _history_reason(self, b):
        """Geçmiş özellikleri NaN iken NEDEN: oturum başı ısınması mı, akış ortasında eksik kova mı (yalnızca etiket; değer üretmez)."""
        gaps = [b - _W * k for k in range(1, HIST_BUCKETS + 1)
                if b - _W * k >= (self._first_b or b) and (b - _W * k) not in self._v4_seen]
        if not gaps:
            return "gecmis_penceresi_yetersiz(ısınma)"
        return "gecmis_penceresi_yetersiz(veri_boslugu:eksik=%s)" % ",".join(_iso(g)[11:19] for g in sorted(gaps))

    def _row(self, b, feats, reason, hist_ok, partial=None):
        return {"window_start_utc": _iso(b), "bucket": b, "features": feats, "status": "ok" if feats else "unavailable",
                "reason": reason, "history_complete": hist_ok, "partial_features": partial}


def _epoch(iso):
    from datetime import datetime, timezone
    return datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
