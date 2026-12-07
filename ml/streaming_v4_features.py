"""Aşama 10 - v4 özelliklerinin GERÇEK ZAMANLI (akış) üreticisi. AI Agent'a BAĞLI DEĞİLDİR (henüz kullanılmıyor).

Amaç: eğitimde kullanılan çevrimdışı özellik çekirdeğinin (`build_v4_features.window_features`) yalnızca
PORT_METRICS yükünden ve geçmişten, GELECEĞE BAKMADAN üretilebildiğini kanıtlamak. Pencere kapatma kuralı
`ml/realtime_features.WindowAggregator` ile aynıdır: bucket = floor(t/5)*5, bucket b yalnızca `b+5 <= now` olunca
kapanır; pencerede port başına SON örnek; <50 ölçülü port -> pencere atılır.

Girdi (PORT_METRICS yükü anahtarları): dpid(int), port_no, rx_packets, tx_packets, rx_bytes_per_sec,
tx_bytes_per_sec, rx_pps, tx_pps, rx_mbps, tx_mbps, link_up, admin_up. Başka hiçbir kaynak kullanılmaz;
statik topoloji ml/topology_v4.json'dan okunur (4 anahtar, 4 ISL bağlantısı, 59 port).
"""
import json
import os
import numpy as np
import build_v4_features as B

TOPOLOGY_FILE = os.path.join(os.path.dirname(__file__), "topology_v4.json")
KEEP_BUCKETS = 12            # en uzun geriye bakış: 6 pencere (+ sayaç için 3) -> 12 yeterli
PAYLOAD_KEYS = ("rx_packets", "tx_packets", "rx_bytes_per_sec", "tx_bytes_per_sec", "rx_pps", "tx_pps", "rx_mbps",
                "tx_mbps", "link_up", "admin_up")


def load_topology(path=TOPOLOGY_FILE):
    t = json.load(open(path, encoding="utf-8"))
    return [tuple(p) for p in t["ports"]], t


def _f(v):
    if v is None or isinstance(v, str):
        return np.nan
    return float(v)


class StreamingV4Features(object):
    def __init__(self, order=None, min_ports=50):
        self.order = order or load_topology()[0]
        self._idx = {p: i for i, p in enumerate(self.order)}
        self.min_ports = min_ports
        self._open = {}                    # bucket -> {(k,port): payload}
        self._panel = {}                   # kapanmış kovalar (yalnızca GEÇMİŞ)
        self.unknown_ports = 0

    def add(self, m, t_utc):
        """PORT_METRICS yükü + epoch zamanı -> kapanan pencerelerin [(bucket_start, özellikler)] listesi."""
        key = ("%016x" % m["dpid"])[-4:], int(m["port_no"])
        if key not in self._idx:
            self.unknown_ports += 1        # statik topolojide olmayan port: özellik üretimi için uydurma yok, sayılır
        else:
            self._open.setdefault(int(t_utc // B.W * B.W), {})[key] = m      # kova içinde son örnek kazanır
        return self.close(t_utc)

    def close(self, now_utc):
        out = []
        for b in sorted(k for k in self._open if k + B.W <= now_utc):
            ports = self._open.pop(b)
            arrs = {f: np.full(len(self.order), np.nan) for f in B.FIELDS}
            for key, m in ports.items():
                i = self._idx[key]
                for f in PAYLOAD_KEYS:
                    arrs[f][i] = _f(m.get(f))
            ok = ~np.isnan(arrs["rx_mbps"]) & ~np.isnan(arrs["tx_mbps"])
            if ok.sum() < self.min_ports:
                continue                    # eğitimle aynı kural
            for f in B.FIELDS:
                arrs[f] = np.where(ok, arrs[f], np.nan)
            self._panel[b] = arrs
            out.append((b, B.window_features(self._panel, b, self.order)))
            for old in [k for k in self._panel if k < b - B.W * KEEP_BUCKETS]:
                del self._panel[old]
        return out
