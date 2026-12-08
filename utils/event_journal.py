"""
Smart SDN (GNS3) - Aşama 10: zaman damgalı olay günlüğü (JSONL)

Controller olaylarını (LINK_DOWN, LINK_UP, LINK_FAILURE, PORT_FAILED, PORT_RECOVERED, ALTERNATIVE_PATH,
PATH_ACTIVE, FAILBACK_COMPLETE ...) epoch/UTC zamanıyla, switch/port kimliğiyle ve deney kimliğiyle tek
satırlık JSON olarak dosyaya ekler. Amaç: arıza deneylerinde olayların hangi saniyede olduğunun ham veriden
kurtarılabilmesi (önceki deneylerde yalnızca `state_*.json` halka tamponu zaman taşıyordu).

YALNIZCA GÖZLEMCİDİR (RuntimeStateWriter ile aynı ilke):
  * EventBus'a yalnızca abone olur; hiçbir olay yayınlamaz, payload'ı DEĞİŞTİRMEZ (yalnızca okur/kopyalar).
  * Agent log satırlarını (ALTERNATIVE_PATH, PATH_ACTIVE, FAILBACK_*) controller logger'ına eklenen
    logging.Handler ile yakalar; log çıktısı değişmez. Hızlı ön süzgeç: METRIC gibi yüksek hacimli
    satırlar için string biçimlendirmesi yapılmaz.
  * Her callback try/except ile sarılıdır; disk hatasında art arda 5 hatadan sonra kendini kapatır.
  * Varsayılan KAPALIDIR: SDN_EVENT_LOG=1 ile açılır (bkz. utils/observability.py).
  * Eksik bilgi sıfırmış gibi yazılmaz: bilinmeyen alan JSON null olarak yazılır / hiç yazılmaz.

Sıra notu: günlük, agentlardan ÖNCE abone olmalıdır; aksi halde iç içe yayınlanan olaylar (LINK_DOWN ->
LINK_FAILURE) ters sırada kaydedilir (bkz. tests/test_event_journal_offline.py::test_order_matches_causality).

Kayıt şeması (schema=1): seq, t_utc (ISO, ms), t_epoch, t_mono, experiment_id, session_id, event, source
("bus" | "log" | "journal"), src_dpid/src_port/dst_dpid/dst_port veya dpid/port, detail{...}.
"""

import datetime
import json
import logging
import os
import re
import threading
import time
import uuid

from utils.event_bus import (LINK_UP, LINK_DOWN, LINK_FAILURE, PORT_HEALTH_CHANGED, TOPO_LINK_ADDED,
                             TOPO_LINK_REMOVED, TOPO_SWITCH_REMOVED, PORT_STATUS_UPDATE, TIMER_TICK)

SCHEMA = 1
MAX_CONSECUTIVE_ERRORS = 5

# Yalnızca log satırı olarak bulunan olaylar -> (log metnindeki anahtar, olay adı)
LOG_EVENTS = (("ALTERNATIVE_PATH trigger", "ALTERNATIVE_PATH"),   # NO_ALTERNATIVE_PATH'i yakalamaz (ayrı satır)
              ("NO_ALTERNATIVE_PATH", "NO_ALTERNATIVE_PATH"),
              ("PATH_ACTIVE", "PATH_ACTIVE"),
              ("FAILBACK_PENDING", "FAILBACK_PENDING"),
              ("FAILBACK_START", "FAILBACK_START"),
              ("FAILBACK_COMPLETE", "FAILBACK_COMPLETE"),
              ("FLOW_INSTALL_START", "FLOW_INSTALL_START"))
_KEYS = tuple(k for k, _ in LOG_EVENTS)
_KV = re.compile(r"(\w+)=([^\s,\]]+)")
_LINK_PAIR = re.compile(r"link=([0-9a-f]+):(\d+)<->([0-9a-f]+):(\d+)")

# Journal'ın kabul ettiği olay adları (belgeleme + test)
REQUIRED_EVENTS = ("LINK_DOWN", "LINK_UP", "LINK_FAILURE", "PORT_FAILED", "PORT_RECOVERED", "ALTERNATIVE_PATH",
                   "PATH_ACTIVE", "FAILBACK_COMPLETE")


def hex_dpid(dpid):
    """int dpid -> 16 haneli hex; zaten str ise olduğu gibi; bilinmiyorsa None."""
    if isinstance(dpid, bool):
        return None
    if isinstance(dpid, int):
        return "%016x" % dpid
    if isinstance(dpid, str):
        return dpid
    return None


def _iso(epoch):
    return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _int_or_none(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


class EventJournal(object):
    """EventBus + controller logger -> JSONL olay günlüğü (yalnızca gözlem)."""

    def __init__(self, event_bus, path, experiment_id=None, logger=None, controller_logger=None,
                 topology_provider=None, clock=time.time, monotonic=time.monotonic, snapshot_interval=60.0):
        self.bus = event_bus
        self.path = path
        self.logger = logger or logging.getLogger(__name__)
        self._clock, self._mono = clock, monotonic
        self.session_id = uuid.uuid4().hex[:12]
        self.experiment_id = experiment_id or ("run-" + datetime.datetime.fromtimestamp(
            clock(), datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        self._topology = topology_provider          # callable -> {"switches": [...], "links": [...]} (salt okunur)
        self._snapshot_interval = snapshot_interval
        self._last_snapshot = None
        self._port_state = {}                       # (dpid, port) -> (link_up, admin_up)
        self.seq = 0
        self.records_written = 0
        self.write_errors = 0
        self.disabled = False
        self._consecutive = 0
        self._lock = threading.Lock()
        self._file = None
        self._handler = None
        self._controller_logger = controller_logger
        self._subs = ((LINK_UP, self._on_link_up), (LINK_DOWN, self._on_link_down), (LINK_FAILURE, self._on_link_failure),
                      (PORT_HEALTH_CHANGED, self._on_port_health), (TOPO_LINK_ADDED, self._on_topo_added),
                      (TOPO_LINK_REMOVED, self._on_topo_removed), (TOPO_SWITCH_REMOVED, self._on_switch_removed),
                      (PORT_STATUS_UPDATE, self._on_port_status), (TIMER_TICK, self._on_tick),
                      ("CONTROLLER_STALL", self._on_stall), ("LINK_DELETE_DEFERRED", self._on_deferred),
                      ("LINK_STALL_SUPPRESSED", self._on_suppressed))
        self._open()
        if self._file is not None:
            for ev, cb in self._subs:
                self.bus.subscribe(ev, cb)
            if controller_logger is not None:
                self._handler = _LogHandler(self._on_log)
                controller_logger.addHandler(self._handler)
            self._emit("JOURNAL_START", "journal", detail={"pid": os.getpid(), "schema": SCHEMA, "path": self.path})
            self._snapshot("start")

    # ------------------------------------------------------------------
    @classmethod
    def from_env(cls, event_bus, logger=None, controller_logger=None, topology_provider=None, environ=None):
        env = environ if environ is not None else os.environ
        if str(env.get("SDN_EVENT_LOG") or "").strip().lower() not in ("1", "true", "yes", "on"):
            return None
        exp = (env.get("SDN_EVENT_EXPERIMENT") or env.get("SDN_DATASET_EXPERIMENT") or "").strip() or None
        path = (env.get("SDN_EVENT_LOG_PATH") or "").strip()
        if not path:
            safe = re.sub(r"[^A-Za-z0-9_.-]", "_", exp or "run")
            path = os.path.join("datasets", "event_logs", safe + ".events.jsonl")
        return cls(event_bus, path, experiment_id=exp, logger=logger, controller_logger=controller_logger,
                   topology_provider=topology_provider)

    def _open(self):
        try:
            d = os.path.dirname(self.path)
            if d:
                os.makedirs(d, exist_ok=True)
            self._file = open(self.path, "a", encoding="utf-8")    # ekleme kipi: önceki oturum asla silinmez
        except OSError:
            self.logger.exception("[EVENT_JOURNAL] dosya açılamadı: %s", self.path)
            self._file, self.disabled = None, True

    def close(self):
        if self._file is None:
            return
        self._emit("JOURNAL_STOP", "journal", detail={"records": self.records_written})
        for ev, cb in self._subs:
            self.bus.unsubscribe(ev, cb)
        if self._handler is not None and self._controller_logger is not None:
            self._controller_logger.removeHandler(self._handler)
        try:
            self._file.close()
        except OSError:
            pass
        self._file = None

    # ------------------------------------------------------------------
    def _emit(self, event, source, ids=None, detail=None, epoch=None):
        """Tek kayıt yazar. Hata controller'a asla yayılmaz."""
        if self.disabled or self._file is None:
            return
        try:
            with self._lock:
                self.seq += 1
                t = self._clock() if epoch is None else epoch
                rec = {"schema": SCHEMA, "seq": self.seq, "t_utc": _iso(t), "t_epoch": round(t, 6),
                       "t_mono": round(self._mono(), 6), "experiment_id": self.experiment_id,
                       "session_id": self.session_id, "event": event, "source": source}
                rec.update(ids or {})
                if detail:
                    rec["detail"] = detail
                self._file.write(json.dumps(rec, separators=(",", ":"), sort_keys=False) + "\n")
                self._file.flush()
            self.records_written += 1
            self._consecutive = 0
        except Exception:
            self.write_errors += 1
            self._consecutive += 1
            if self._consecutive >= MAX_CONSECUTIVE_ERRORS:
                self.disabled = True
                self.logger.error("[EVENT_JOURNAL] art arda %d hata; günlük kapatıldı (controller etkilenmez)",
                                  self._consecutive)

    @staticmethod
    def _link_ids(link):
        if not isinstance(link, dict):
            return {}
        return {"src_dpid": hex_dpid(link.get("src_dpid")), "src_port": _int_or_none(link.get("src_port")),
                "dst_dpid": hex_dpid(link.get("dst_dpid")), "dst_port": _int_or_none(link.get("dst_port"))}

    def _safe(self, fn, *a):
        try:
            fn(*a)
        except Exception:
            self.write_errors += 1

    # ---- EventBus abonelikleri (hepsi salt okuma) ----------------------
    def _on_link_up(self, link):
        self._safe(self._emit, "LINK_UP", "bus", self._link_ids(link))

    def _on_link_down(self, link):
        self._safe(self._emit, "LINK_DOWN", "bus", self._link_ids(link))

    def _on_link_failure(self, link):
        detail = {"reason": link.get("reason")} if isinstance(link, dict) and link.get("reason") else None
        self._safe(self._emit, "LINK_FAILURE", "bus", self._link_ids(link), detail)

    def _on_port_health(self, ev):
        def run():
            new, old = ev.get("new_state"), ev.get("old_state")
            name = {"FAILED": "PORT_FAILED", "DEGRADED": "PORT_DEGRADED"}.get(new)
            if name is None:
                name = "PORT_RECOVERED" if new == "HEALTHY" else "PORT_HEALTH_" + str(new)
            self._emit(name, "bus", {"dpid": hex_dpid(ev.get("dpid")), "port": _int_or_none(ev.get("port_no"))},
                       {"old_state": old, "new_state": new, "reason": ev.get("reason"),
                        "drop_ratio": ev.get("drop_ratio"), "error_ratio": ev.get("error_ratio"),
                        "consecutive": ev.get("consecutive")})
        self._safe(run)

    def _on_topo_added(self, link):
        self._safe(self._emit, "TOPO_LINK_ADDED", "bus", self._link_ids(link))
        self._safe(self._snapshot, "link_added")

    def _on_topo_removed(self, link):
        self._safe(self._emit, "TOPO_LINK_REMOVED", "bus", self._link_ids(link))
        self._safe(self._snapshot, "link_removed")

    def _on_switch_removed(self, payload):
        self._safe(self._emit, "SWITCH_REMOVED", "bus", {"dpid": hex_dpid((payload or {}).get("dpid"))})
        self._safe(self._snapshot, "switch_removed")

    def _on_port_status(self, payload):
        """Port link/admin durumu DEĞİŞİNCE kaydeder (ilk görüm kayıt üretmez; durum bilinmez, 'değişti' denmez)."""
        def run():
            dpid = payload.get("dpid")
            for p in payload.get("ports") or []:
                key, new = (dpid, p.get("port_no")), (p.get("link_up"), p.get("admin_up"))
                old = self._port_state.get(key)
                self._port_state[key] = new
                if old is not None and old != new:
                    self._emit("PORT_STATE_CHANGE", "bus", {"dpid": hex_dpid(dpid), "port": _int_or_none(p.get("port_no"))},
                               {"name": p.get("name"), "link_up": [old[0], new[0]], "admin_up": [old[1], new[1]]})
        self._safe(run)

    def _on_stall(self, payload):
        self._safe(self._emit, "CONTROLLER_STALL", "bus", None, {"lag_s": (payload or {}).get("lag_s")})

    def _on_deferred(self, link):
        self._safe(self._emit, "LINK_DELETE_DEFERRED", "bus", self._link_ids(link), {"stall_s": (link or {}).get("stall_s")})

    def _on_suppressed(self, link):
        d = {"stall_s": (link or {}).get("stall_s"), "deferred_s": (link or {}).get("deferred_s")}
        self._safe(self._emit, "LINK_STALL_SUPPRESSED", "bus", self._link_ids(link), d)

    def _on_tick(self, _payload):
        def run():
            now = self._mono()
            if self._snapshot_interval and (self._last_snapshot is None or now - self._last_snapshot >= self._snapshot_interval):
                self._snapshot("periodic")
        self._safe(run)

    def _snapshot(self, reason):
        self._last_snapshot = self._mono()
        if self._topology is None:
            return
        try:
            topo = self._topology()
        except Exception:
            topo = None
        if not topo:
            self._emit("TOPOLOGY_SNAPSHOT", "journal", detail={"reason": reason, "available": False})
            return
        self._emit("TOPOLOGY_SNAPSHOT", "journal", detail={
            "reason": reason, "available": True, "switch_count": len(topo.get("switches") or []),
            "link_count": len(topo.get("links") or []), "switches": topo.get("switches"), "links": topo.get("links")})

    # ---- log satırlarından olaylar -------------------------------------
    def _on_log(self, record):
        msg = record.msg
        if not isinstance(msg, str) or not any(k in msg for k in _KEYS):
            return                                   # METRIC vb. yüksek hacimli satırlar: biçimlendirme yapılmaz
        text = record.getMessage()
        name = next((n for k, n in LOG_EVENTS if k in text), None)
        if name is None:
            return
        if name == "ALTERNATIVE_PATH" and "NO_ALTERNATIVE_PATH" in text:
            name = "NO_ALTERNATIVE_PATH"
        kv = dict(_KV.findall(text))
        ids = {}
        m = _LINK_PAIR.search(text)
        if m:
            ids = {"src_dpid": m.group(1), "src_port": int(m.group(2)), "dst_dpid": m.group(3), "dst_port": int(m.group(4))}
        elif "src_dpid" in kv and "dst_dpid" in kv:
            ids = {"src_dpid": kv.get("src_dpid"), "src_port": _int_or_none(kv.get("src_port")),
                   "dst_dpid": kv.get("dst_dpid"), "dst_port": _int_or_none(kv.get("dst_port"))}
        detail = {k: kv[k] for k in ("trigger", "reason", "hop_count", "flows", "pairs", "removed", "stable_seconds") if k in kv}
        pm = re.search(r"path=\[([^\]]*)\]", text)
        if pm:
            detail["path"] = [x.strip() for x in pm.group(1).split(",") if x.strip()]
        self._emit(name, "log", ids, detail or None, epoch=record.created)


class _LogHandler(logging.Handler):
    def __init__(self, sink):
        super(_LogHandler, self).__init__(level=logging.INFO)
        self._sink = sink

    def emit(self, record):
        try:
            self._sink(record)
        except Exception:
            pass                                    # gözlemci hatası controller log akışını bozmamalı
