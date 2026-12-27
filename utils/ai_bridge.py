"""Aşama 10.6 - Controller <-> AI Agent süreçler-arası YALNIZCA GÖZLEM köprüsü (yalnızca standart kütüphane).

Mimari: AI Agent ayrı bir Python sürecinde (ml/.venv: sklearn/pandas/numpy 2.x) çalışır; Controller'ın
Python ortamına hiçbir bağımlılık eklenmez. Köprü TEK YÖNLÜDÜR:

  Controller süreci (sistem python3)                AI süreci (ml/.venv)
  EventBus --> AIEventForwarder --UNIX datagram--> AIEventReceiver --> kendi EventBus --> AnomalyDetectionAgent

* Yalnızca gözlem olayları iletilir (FORWARDED_EVENTS). AI sürecinden Controller'a geri kanal YOKTUR;
  Controller bu soketten hiçbir şey okumaz, dolayısıyla AI hiçbir komut gönderemez.
* Gönderim engellemez (non-blocking datagram); alıcı yoksa/doluysa/çöktüyse olay sessizce atılır
  (sayaçlarla). Hiçbir hata EventBus akışına çıkmaz.
* Soket dosyası 0600 izinlidir (yalnızca aynı kullanıcı); alıcı yalnızca beyaz listedeki olayları ve
  sınırlı boyuttaki JSON'u kabul eder.
"""
import json
import logging
import os
import socket

from utils.event_bus import (PORT_METRICS, LINK_FAILURE, LINK_UP, PORT_HEALTH_CHANGED,
                             TIMER_TICK, TOPO_SWITCH_REMOVED)

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SOCKET = os.path.join(_ROOT, "runtime", "ai_events.sock")
FORWARDED_EVENTS = (PORT_METRICS, LINK_FAILURE, LINK_UP, PORT_HEALTH_CHANGED, TIMER_TICK, TOPO_SWITCH_REMOVED)
MAX_DATAGRAM = 60000


def encode(event, payload):
    data = json.dumps({"e": event, "p": payload if isinstance(payload, dict) else {}},
                      separators=(",", ":"), default=str).encode()
    if len(data) > MAX_DATAGRAM:
        raise ValueError("olay çok büyük")
    return data


def decode(data):
    """Geçerli (olay, payload) döner; geçersizse None (beyaz liste dışı, bozuk JSON, yanlış tip)."""
    try:
        msg = json.loads(data.decode())
        ev, p = msg["e"], msg["p"]
    except Exception:
        return None
    if ev not in FORWARDED_EVENTS or not isinstance(p, dict):
        return None
    return ev, p

""" Bu sınıf Controller tarafındaki EventBus olaylarına abone olmakta 
    ve aldığı olayları Unix Socket üzerinden yapay zekâ ajanına göndermektedir."""
class AIEventForwarder(object):
    """Controller tarafı: EventBus olaylarını AI sürecine iletir. Başka hiçbir şey yapmaz."""

    def __init__(self, event_bus, path=None, logger=None):
        self.bus = event_bus
        self.path = path or DEFAULT_SOCKET
        self.logger = logger or logging.getLogger(__name__)
        self.sent = self.dropped = 0
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self._sock.setblocking(False)
        self._warned = False
        for ev in FORWARDED_EVENTS:
            event_bus.subscribe(ev, self._make_cb(ev))

    @classmethod
    def from_env(cls, event_bus, logger=None, environ=None):
        env = environ if environ is not None else os.environ
        val = (env.get("SDN_AI_AGENT") or "").strip().lower()
        log = logger or logging.getLogger(__name__)
        if val in ("", "0", "false", "no", "off"):
            return None
        if val not in ("1", "true", "yes", "on", "shadow"):
            log.warning("[AI] SDN_AI_AGENT=%r tanınmıyor; yalnızca 'shadow' desteklenir -> AI köprüsü KAPALI", val)
            return None
        fwd = cls(event_bus, path=(env.get("SDN_AI_SOCKET") or "").strip() or None, logger=log)
        log.info("[AI] SHADOW köprüsü etkin (olaylar %s soketine tek yönlü iletilir; AI süreci ayrı başlatılır)", fwd.path)
        return fwd

    def _make_cb(self, ev):
        def cb(payload):
            self.forward(ev, payload)
        return cb

    def forward(self, ev, payload):
        try:
            self._sock.sendto(encode(ev, payload), self.path)
            self.sent += 1
        except Exception:                       # alıcı yok / dolu / çok büyük: Controller etkilenmez
            self.dropped += 1
            if not self._warned:
                self._warned = True
                self.logger.info("[AI] AI süreci dinlemiyor veya meşgul; olaylar atılıyor (Controller etkilenmez)")

""" Bu sınıf AI Agent tarafında çalışmakta, gönderilen verileri almakta ve 
    yapay zekâ ajanının kendi EventBus sisteminde yayınlamaktadır."""
class AIEventReceiver(object):
    """AI süreci tarafı: soketi dinler, geçerli olayları yerel EventBus'a yayınlar."""

    def __init__(self, event_bus, path=None, logger=None, tick_sec=1.0):
        self.bus = event_bus
        self.path = path or DEFAULT_SOCKET
        self.logger = logger or logging.getLogger(__name__)
        self.received = self.rejected = 0
        self.tick_sec = tick_sec
        d = os.path.dirname(self.path)
        os.makedirs(d, mode=0o700, exist_ok=True)
        self._claim_path()
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        old = os.umask(0o177)                    # soket dosyası 0600
        try:
            self._sock.bind(self.path)
        finally:
            os.umask(old)
        self._sock.settimeout(tick_sec)

    def _claim_path(self):
        if not os.path.exists(self.path):
            return
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            probe.connect(self.path)
            # datagram soketinde connect, dinleyen yoksa ECONNREFUSED verir; verdiyse bayat dosyadır
        except (ConnectionRefusedError, FileNotFoundError):
            os.unlink(self.path)
            return
        finally:
            probe.close()
        raise RuntimeError("başka bir AI süreci bu soketi dinliyor: %s" % self.path)

    def poll_once(self):
        """Bir olay bekler (en çok tick_sec). Zaman aşımında TIMER_TICK yayınlar (pencerelerin kapanması için)."""
        try:
            data = self._sock.recv(MAX_DATAGRAM + 1024)
        except socket.timeout:
            self.bus.publish(TIMER_TICK, {})
            return None
        msg = decode(data)
        if msg is None:
            self.rejected += 1
            return None
        self.received += 1
        self.bus.publish(msg[0], msg[1])
        return msg[0]

    def close(self):
        try:
            self._sock.close()
        finally:
            try:
                os.unlink(self.path)
            except OSError:
                pass
