"""
Smart SDN (GNS3) - Aşama 10: bağlantı (iki uç) telemetrisi, JSONL

Her TIMER_TICK'te (≈5 sn) her ISL bağlantısı için iki ucun paket sayaçlarını ve türetilmiş ölçümleri yazar:
  * uç başına: örnek yaşı, rx/tx paket sayacı (kümülatif), rx/tx pps, link_up/admin_up, errors/dropped
  * bağlantı: anlık uyuşmazlık (|tx_a-rx_b|+|tx_b-rx_a|, pps), oran, 15 sn "karşıya ulaşmayan paket"
    (sayaç farkı; v4 özelliği link_unreceived_pkts_15s ile aynı tanım), LLDP son görülme yaşı
  * topology_state: "up" (controller bağlantıyı görüyor) | "down" (kalktı; sayaçlar KAYDEDİLMEYE DEVAM EDER —
    arıza imzası tam bu aralıkta oluşur) | "unknown"

DÜRÜSTLÜK İLKESİ: ölçülemeyen değer JSON null'dır, 0 DEĞİL. Her kayıtta `quality` listesi nedenleri söyler
(stale_a, missing_b, no_history_15s, counter_reset, lldp_unavailable ...).

YALNIZCA GÖZLEMCİDİR: PORT_METRICS ve TIMER_TICK'e abone olur; yayın yapmaz, payload'ı değiştirmez; callback
hataları yutulur; ağır işlem yok (4 bağlantı x ~10 alan / 5 sn). Varsayılan KAPALI: SDN_LINK_TELEMETRY=1.

Gerçek zaman notu (tests/…/ml/streaming_v4_features.py ile birlikte): uç sayaçları ve pps AI Agent'a iletilen
PORT_METRICS'ten türetilir -> gerçek zamanlı üretilebilir. `lldp_*` alanları yalnızca controller içindeki os_ken
`switches` servisinden okunur ve AI köprüsünden İLETİLMEZ -> şimdilik YALNIZCA SONRADAN ANALİZ.
"""

import collections
import json
import logging
import os
import re
import time
import datetime

from utils.event_bus import PORT_METRICS, TIMER_TICK, TOPO_LINK_ADDED
from utils.event_journal import hex_dpid, _iso

SCHEMA = 1
STALE_SEC = 8.0            # bundan eski uç örneği "bayat"
BACK_SEC = 15.0            # sayaç farkı penceresi
BACK_TOL = 3.0             # geçmiş örnek BACK_SEC ± bu kadar içinde aranır
MAX_CONSECUTIVE_ERRORS = 5
HISTORY_LEN = 8
_FIELDS = ("rx_packets", "tx_packets", "rx_errors", "tx_errors", "rx_dropped", "tx_dropped")


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return v


class LinkTelemetry(object):
    def __init__(self, event_bus, path, links_provider, experiment_id=None, lldp_provider=None, logger=None,
                 clock=time.time, monotonic=time.monotonic):
        self.bus, self.path = event_bus, path
        self._links_provider = links_provider         # callable -> [{"src_dpid","src_port","dst_dpid","dst_port"}] (şu an UP)
        self._lldp_provider = lldp_provider           # callable -> {(sd,sp,dd,dp): epoch} veya None
        self.logger = logger or logging.getLogger(__name__)
        self._clock, self._mono = clock, monotonic
        self.experiment_id = experiment_id or ("run-" + datetime.datetime.fromtimestamp(
            clock(), datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        self._last = {}                               # (dpid,port) -> {"m": mono, ...alanlar}
        self._hist = collections.defaultdict(lambda: collections.deque(maxlen=HISTORY_LEN))
        self._known = {}                              # kanonik uç çifti -> link dict (kalkan bağlantıyı da izlemek için)
        self.records_written = self.write_errors = 0
        self.disabled = False
        self._consecutive = 0
        self._file = None
        try:
            d = os.path.dirname(self.path)
            if d:
                os.makedirs(d, exist_ok=True)
            self._file = open(self.path, "a", encoding="utf-8")
        except OSError:
            self.logger.exception("[LINK_TELEMETRY] dosya açılamadı: %s", self.path)
            self.disabled = True
            return
        self.bus.subscribe(PORT_METRICS, self._on_metrics)
        self.bus.subscribe(TIMER_TICK, self._on_tick)
        self.bus.subscribe(TOPO_LINK_ADDED, self._on_link_added)

    @classmethod
    def from_env(cls, event_bus, links_provider, lldp_provider=None, logger=None, environ=None):
        env = environ if environ is not None else os.environ
        if str(env.get("SDN_LINK_TELEMETRY") or "").strip().lower() not in ("1", "true", "yes", "on"):
            return None
        exp = (env.get("SDN_EVENT_EXPERIMENT") or env.get("SDN_DATASET_EXPERIMENT") or "").strip() or None
        path = (env.get("SDN_LINK_TELEMETRY_PATH") or "").strip()
        if not path:
            safe = re.sub(r"[^A-Za-z0-9_.-]", "_", exp or "run")
            path = os.path.join("datasets", "event_logs", safe + ".link_telemetry.jsonl")
        return cls(event_bus, path, links_provider, experiment_id=exp, lldp_provider=lldp_provider, logger=logger)

    def close(self):
        if self._file is None:
            return
        for ev, cb in ((PORT_METRICS, self._on_metrics), (TIMER_TICK, self._on_tick), (TOPO_LINK_ADDED, self._on_link_added)):
            self.bus.unsubscribe(ev, cb)
        try:
            self._file.close()
        except OSError:
            pass
        self._file = None

    # ------------------------------------------------------------------
    @staticmethod
    def _canon(l):
        a, b = (l["src_dpid"], l["src_port"]), (l["dst_dpid"], l["dst_port"])
        return (a, b) if a <= b else (b, a)

    def _remember(self, l):
        try:
            self._known[self._canon(l)] = {k: l[k] for k in ("src_dpid", "src_port", "dst_dpid", "dst_port")}
        except (KeyError, TypeError):
            pass

    def _on_link_added(self, link):
        self._remember(link)

    def _on_metrics(self, m):
        try:
            key = (m["dpid"], m["port_no"])
            rec = {"m": self._mono(), "rx_pps": _num(m.get("rx_pps")), "tx_pps": _num(m.get("tx_pps")),
                   "link_up": m.get("link_up"), "admin_up": m.get("admin_up")}
            for f in _FIELDS:
                rec[f] = _num(m.get(f))
            self._last[key] = rec
            self._hist[key].append((rec["m"], rec["rx_packets"], rec["tx_packets"]))
        except Exception:
            self.write_errors += 1

    def _on_tick(self, _payload):
        if self.disabled or self._file is None:
            return
        try:
            self._write_tick()
            self._consecutive = 0
        except Exception:
            self.write_errors += 1
            self._consecutive += 1
            if self._consecutive >= MAX_CONSECUTIVE_ERRORS:
                self.disabled = True
                self.logger.error("[LINK_TELEMETRY] art arda %d hata; kapatıldı (controller etkilenmez)", self._consecutive)

    # ------------------------------------------------------------------
    def _end(self, now_m, dpid, port, q, tag):
        s = self._last.get((dpid, port))
        if s is None:
            q.append("missing_" + tag)
            return {"dpid": hex_dpid(dpid), "port": port, "sample_age_s": None, "rx_packets": None, "tx_packets": None,
                    "rx_pps": None, "tx_pps": None, "link_up": None, "admin_up": None, "rx_errors": None,
                    "tx_errors": None, "rx_dropped": None, "tx_dropped": None}
        age = round(now_m - s["m"], 3)
        if age > STALE_SEC:
            q.append("stale_" + tag)
        return {"dpid": hex_dpid(dpid), "port": port, "sample_age_s": age, "rx_packets": s["rx_packets"],
                "tx_packets": s["tx_packets"], "rx_pps": s["rx_pps"], "tx_pps": s["tx_pps"], "link_up": s["link_up"],
                "admin_up": s["admin_up"], "rx_errors": s["rx_errors"], "tx_errors": s["tx_errors"],
                "rx_dropped": s["rx_dropped"], "tx_dropped": s["tx_dropped"]}

    def _back(self, key, now_m):
        """BACK_SEC öncesine en yakın geçmiş örnek (BACK_TOL içinde) veya None."""
        best = None
        for m, rx, tx in self._hist.get(key, ()):
            age = now_m - m
            if abs(age - BACK_SEC) <= BACK_TOL and (best is None or abs(age - BACK_SEC) < abs(best[0] - BACK_SEC)):
                best = (age, rx, tx)
        return best

    def _write_tick(self):
        now_m, now_e = self._mono(), self._clock()
        current = {}
        for l in (self._links_provider() or []):
            self._remember(l)
            current[self._canon(l)] = True
        lldp = None
        if self._lldp_provider is not None:
            try:
                lldp = self._lldp_provider()
            except Exception:
                lldp = None
        for ck, l in sorted(self._known.items()):
            q = []
            a, b = ck
            ea, eb = self._end(now_m, a[0], a[1], q, "a"), self._end(now_m, b[0], b[1], q, "b")
            ok = ea["rx_pps"] is not None and eb["rx_pps"] is not None and ea["tx_pps"] is not None and \
                eb["tx_pps"] is not None and not any(x.startswith(("stale", "missing")) for x in q)
            mism = ratio = None
            if ok:
                mism = abs(ea["tx_pps"] - eb["rx_pps"]) + abs(eb["tx_pps"] - ea["rx_pps"])
                traffic = (ea["rx_pps"] + ea["tx_pps"] + eb["rx_pps"] + eb["tx_pps"]) / 2.0
                mism, ratio = round(mism, 4), round(mism / (traffic + 1.0), 4)
            unrec = None
            ba, bb = self._back(a, now_m), self._back(b, now_m)
            if not ok:
                pass
            elif ba is None or bb is None or None in (ba[1], ba[2], bb[1], bb[2], ea["rx_packets"], ea["tx_packets"],
                                                       eb["rx_packets"], eb["tx_packets"]):
                q.append("no_history_15s")
            else:
                d = [ea["rx_packets"] - ba[1], ea["tx_packets"] - ba[2], eb["rx_packets"] - bb[1], eb["tx_packets"] - bb[2]]
                if min(d) < 0:
                    q.append("counter_reset")
                else:
                    unrec = max(0, d[1] - d[2]) + max(0, d[3] - d[0])
            lldp_age = {"a_to_b": None, "b_to_a": None}
            if lldp is None:
                q.append("lldp_unavailable")
            else:
                for name, k in (("a_to_b", (a[0], a[1], b[0], b[1])), ("b_to_a", (b[0], b[1], a[0], a[1]))):
                    ts = lldp.get(k)
                    lldp_age[name] = None if ts is None else round(now_e - ts, 3)
                if lldp_age["a_to_b"] is None and lldp_age["b_to_a"] is None:
                    q.append("lldp_link_not_listed")      # bağlantı kalktıysa LLDP kaydı da silinir: bilgi yok, 0 değil
            rec = {"schema": SCHEMA, "t_utc": _iso(now_e), "t_epoch": round(now_e, 6), "t_mono": round(now_m, 6),
                   "experiment_id": self.experiment_id, "kind": "LINK",
                   "link_id": "%s:%s<->%s:%s" % (hex_dpid(a[0]), a[1], hex_dpid(b[0]), b[1]),
                   "topology_state": "up" if ck in current else ("down" if current else "unknown"),
                   "a": ea, "b": eb, "mismatch_pps": mism, "mismatch_ratio": ratio,
                   "unreceived_pkts_15s": unrec, "lldp_age_s": lldp_age, "quality": q}
            self._file.write(json.dumps(rec, separators=(",", ":")) + "\n")
            self.records_written += 1
        self._file.flush()
