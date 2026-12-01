"""Aşama 10.6 - Controller <-> AI köprüsü (yalnızca standart kütüphane; sistem python3 ile çalışır).
GNS3/Docker/switch yok: gerçek SDNController nesnesi çevrimdışı örneklenir.
    python3 -m pytest -q tests/test_anomaly_controller_offline.py
"""
import logging
import os
import socket
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import ai_bridge
from utils.ai_bridge import AIEventForwarder, AIEventReceiver, FORWARDED_EVENTS, encode, decode
from utils.event_bus import (EventBus, PORT_METRICS, LINK_FAILURE, TIMER_TICK, RECOVERY_REQUEST,
                             LINK_DOWN, TOPO_LINK_ADDED)

LOG = logging.getLogger("t")


def _subs(bus):
    return {k: len(v) for k, v in bus._subscribers.items() if v}


class CodecTest(unittest.TestCase):
    def test_roundtrip_preserves_types(self):
        p = {"dpid": 3, "port_no": 2, "rx_mbps": 1.5, "link_up": True, "admin_up": None, "name": "s3-eth2"}
        self.assertEqual(decode(encode(PORT_METRICS, p)), (PORT_METRICS, p))

    def test_rejects_non_whitelisted_malformed_and_oversize(self):
        self.assertIsNone(decode(encode(RECOVERY_REQUEST, {"x": 1})))     # komut türü olay geçmez
        self.assertIsNone(decode(b"not json"))
        self.assertIsNone(decode(b'{"e":"PORT_METRICS","p":[1]}'))
        with self.assertRaises(ValueError):
            encode(PORT_METRICS, {"x": "a" * 70000})

    def test_no_command_events_are_forwarded(self):
        for bad in (RECOVERY_REQUEST, LINK_DOWN, TOPO_LINK_ADDED):
            self.assertNotIn(bad, FORWARDED_EVENTS)


class FromEnvTest(unittest.TestCase):
    def test_default_and_off_create_nothing(self):
        for env in ({}, {"SDN_AI_AGENT": ""}, {"SDN_AI_AGENT": "0"}, {"SDN_AI_AGENT": "off"}):
            bus = EventBus(LOG)
            self.assertIsNone(AIEventForwarder.from_env(bus, LOG, environ=env))
            self.assertEqual(_subs(bus), {})

    def test_unknown_mode_refused(self):
        for val in ("active", "auto", "enforce"):
            bus = EventBus(LOG)
            self.assertIsNone(AIEventForwarder.from_env(bus, LOG, environ={"SDN_AI_AGENT": val}))
            self.assertEqual(_subs(bus), {})


class ForwarderTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.path = os.path.join(self.d, "ai.sock")

    def test_no_listener_is_harmless_and_counted(self):
        bus = EventBus(LOG)
        f = AIEventForwarder(bus, self.path, LOG)
        for i in range(5):
            bus.publish(PORT_METRICS, {"dpid": 1, "port_no": i})
        self.assertEqual((f.sent, f.dropped), (0, 5))

    def test_events_arrive_and_forwarder_cannot_receive(self):
        bus, abus = EventBus(LOG), EventBus(LOG)
        got = []
        for ev in FORWARDED_EVENTS:
            abus.subscribe(ev, lambda p, ev=ev: got.append((ev, p)))
        rx = AIEventReceiver(abus, self.path, LOG, tick_sec=0.05)
        self.addCleanup(rx.close)
        f = AIEventForwarder(bus, self.path, LOG)
        bus.publish(PORT_METRICS, {"dpid": 1, "port_no": 1, "rx_mbps": 2.0})
        bus.publish(RECOVERY_REQUEST, {"secret": 1})       # iletilmemeli
        bus.publish(LINK_FAILURE, {"src_dpid": 1, "dst_dpid": 2})
        while rx.poll_once() is not None:
            pass
        self.assertEqual([e for e, _ in got if e != TIMER_TICK], [PORT_METRICS, LINK_FAILURE])
        self.assertEqual(f.sent, 2)
        self.assertEqual(oct(os.stat(self.path).st_mode & 0o777), "0o600")
        # geri kanal yok: Controller soketi hiçbir yerden okumaz
        self.assertFalse(hasattr(f, "recv") or hasattr(f, "poll_once"))

    def test_receiver_rejects_garbage_datagram(self):
        abus = EventBus(LOG)
        rx = AIEventReceiver(abus, self.path, LOG, tick_sec=0.05)
        self.addCleanup(rx.close)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        s.sendto(b"garbage", self.path)
        s.sendto(encode(RECOVERY_REQUEST, {}), self.path)
        rx.poll_once(); rx.poll_once()
        s.close()
        self.assertEqual((rx.received, rx.rejected), (0, 2))

    def test_stale_socket_file_reclaimed_but_live_one_refused(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); s.bind(self.path); s.close()   # bayat dosya
        rx = AIEventReceiver(EventBus(LOG), self.path, LOG, tick_sec=0.05)
        self.addCleanup(rx.close)
        with self.assertRaises(RuntimeError):
            AIEventReceiver(EventBus(LOG), self.path, LOG)


class RealControllerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import controller.sdn_controller as m
        except ImportError as exc:
            raise unittest.SkipTest("os_ken yok: %s" % exc)
        cls.m = m

    def _make(self, env):
        with mock.patch.dict(os.environ, env, clear=False):
            for k in ("SDN_AI_AGENT", "SDN_AI_SOCKET"):
                if k not in env:
                    os.environ.pop(k, None)
            os.environ.pop("SDN_DATASET", None)
            ctl = self.m.SDNController()
        self.addCleanup(lambda: [t.kill() for t in (ctl.stats_thread, getattr(ctl, "state_thread", None)) if t])
        return ctl

    def test_default_off_controller_unchanged(self):
        ctl = self._make({})
        self.assertIsNone(ctl.ai_forwarder)
        for name in ("monitoring_agent", "failure_agent", "routing_agent", "recovery_agent"):
            self.assertIsNotNone(getattr(ctl, name))

    def test_enabled_without_ai_process_controller_still_works(self):
        base = self._make({})
        sock = os.path.join(tempfile.mkdtemp(), "none.sock")
        ai = self._make({"SDN_AI_AGENT": "shadow", "SDN_AI_SOCKET": sock})
        self.assertIsNotNone(ai.ai_forwarder)
        for ev in (PORT_METRICS, TIMER_TICK, LINK_FAILURE):
            ai.event_bus.publish(ev, {"dpid": 1, "port_no": 1})
        self.assertEqual(ai.ai_forwarder.sent, 0)
        # dört ajanın abonelikleri aynı; köprü yalnızca ek abone
        for k, n in _subs(base.event_bus).items():
            self.assertGreaterEqual(_subs(ai.event_bus).get(k, 0), n)

    def test_forwarder_construction_crash_does_not_break_controller(self):
        with mock.patch.object(self.m.AIEventForwarder, "from_env", side_effect=RuntimeError("boom")):
            ctl = self._make({"SDN_AI_AGENT": "shadow"})
        self.assertIsNone(ctl.ai_forwarder)
        self.assertIsNotNone(ctl.recovery_agent)

    def test_controller_has_no_ai_imports_that_need_ml_packages(self):
        src = open(self.m.__file__).read()
        for bad in ("sklearn", "pandas", "joblib", "numpy", "anomaly_agent"):
            self.assertNotIn("import " + bad, src)
            self.assertNotIn("from " + bad, src)
        self.assertNotIn("from agents.anomaly_agent", src)


if __name__ == "__main__":
    unittest.main()
