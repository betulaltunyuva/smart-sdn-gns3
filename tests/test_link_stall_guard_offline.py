"""Controller duraksaması sonrası sahte LINK_DOWN koruması — çevrimdışı birim + entegrasyon testleri (GNS3/switch yok).
    python3 -m unittest tests.test_link_stall_guard_offline
Gerçek SDNController.link_add_handler / link_delete_handler kodu, EventBus + Monitoring/FailureDetection ajanlarıyla birlikte çalıştırılır.
"""
import logging
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from controller.sdn_controller import SDNController
from utils.event_bus import EventBus, LINK_DOWN, LINK_FAILURE, LINK_UP, TOPO_LINK_REMOVED
from utils.link_stall_guard import LinkStallGuard
from agents import MonitoringAgent, FailureDetectionAgent

LOG = logging.getLogger("t")
A, B = (0x1, 17), (0x2, 4)
FWD, REV = (A[0], A[1], B[0], B[1]), (B[0], B[1], A[0], A[1])


class Clock(object):
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def ev(direction):
    s = types.SimpleNamespace
    return s(link=s(src=s(dpid=direction[0], port_no=direction[1]), dst=s(dpid=direction[2], port_no=direction[3])))


class Harness(object):
    """SDNController'ın GERÇEK link handler'ları, ince bir sahte 'self' üzerinde."""
    def __init__(self):
        self.clock = Clock()
        self.bus = EventBus(LOG)
        self.seen = []
        for n in (LINK_DOWN, LINK_UP, LINK_FAILURE, TOPO_LINK_REMOVED, "CONTROLLER_STALL", "LINK_DELETE_DEFERRED", "LINK_STALL_SUPPRESSED"):
            self.bus.subscribe(n, lambda p, n=n: self.seen.append(n))
        MonitoringAgent(self.bus, LOG)
        FailureDetectionAgent(self.bus, LOG)
        c = types.SimpleNamespace(link_directions=set(), links={}, logger=LOG, event_bus=self.bus, topo_updates=0)
        c._link_tuple, c._link_key = SDNController._link_tuple, SDNController._link_key
        c._update_topology = lambda: setattr(c, "topo_updates", c.topo_updates + 1)
        c._apply_link_delete = types.MethodType(SDNController._apply_link_delete, c)
        c.stall_guard = LinkStallGuard(c._apply_link_delete, publish=self.bus.publish, logger=None, clock=self.clock)
        self.c = c
        self.add, self.delete = (lambda d: SDNController.link_add_handler(c, ev(d))), (lambda d: SDNController.link_delete_handler(c, ev(d)))
        self.add(FWD)
        self.add(REV)
        self.seen[:] = []

    def stall(self, secs):
        self.clock.t += secs                      # süreç duraksadı: tik çalışmadı

    def tick_after_stall(self):
        self.c.stall_guard.tick()


class StallGuardTests(unittest.TestCase):
    def test_no_stall_real_failure_is_immediate(self):
        h = Harness()
        h.clock.t += 0.5; h.c.stall_guard.tick()
        h.delete(FWD); h.delete(REV)
        self.assertEqual(h.seen.count(LINK_DOWN), 1)
        self.assertEqual(h.seen.count(LINK_FAILURE), 1)
        self.assertEqual(h.c.links, {})
        self.assertNotIn("LINK_DELETE_DEFERRED", h.seen)

    def test_stall_then_lldp_returns_is_suppressed_not_silent(self):
        h = Harness()
        h.stall(14.0)                              # handler, tik ölçülmeden ÖNCE çalışır (en kötü sıra)
        h.delete(FWD); h.delete(REV)
        self.assertEqual(h.seen.count("LINK_DELETE_DEFERRED"), 1)
        self.assertNotIn(LINK_DOWN, h.seen)
        self.assertEqual(len(h.c.links), 1)        # bağlantı topolojide kalır
        h.tick_after_stall()
        h.clock.t += 1.3
        h.add(FWD); h.add(REV)                     # LLDP geri geldi
        self.assertEqual(h.c.stall_guard.resolve(next(iter(h.c.links))), "suppressed")
        self.assertEqual(h.seen.count("LINK_STALL_SUPPRESSED"), 1)
        self.assertNotIn(LINK_DOWN, h.seen)
        self.assertNotIn(LINK_FAILURE, h.seen)
        self.assertEqual(h.seen.count("CONTROLLER_STALL"), 1)

    def test_stall_but_link_really_down_is_still_detected_after_confirm(self):
        h = Harness()
        h.stall(14.0)
        h.delete(FWD); h.delete(REV)
        self.assertNotIn(LINK_DOWN, h.seen)
        key = next(iter(h.c.links))
        h.clock.t += 4.0                           # LLDP gelmedi
        self.assertEqual(h.c.stall_guard.resolve(key), "confirmed")
        self.assertEqual(h.seen.count(LINK_DOWN), 1)       # gerçek arıza gecikmeli de olsa algılandı
        self.assertEqual(h.seen.count(LINK_FAILURE), 1)
        self.assertEqual(h.c.links, {})
        self.assertEqual(h.c.link_directions, set())

    def test_partial_lldp_return_is_treated_as_failure(self):
        h = Harness()
        h.stall(14.0)
        h.delete(FWD); h.delete(REV)
        key = next(iter(h.c.links))
        h.add(FWD)                                 # yalnız tek yön döndü
        self.assertEqual(h.c.stall_guard.resolve(key), "confirmed")
        self.assertEqual(h.c.links.get(key) is not None, True)   # tek yön aktif: eski (guard'sız) davranışla aynı

    def test_grace_window_expires(self):
        h = Harness()
        h.stall(14.0); h.tick_after_stall()
        for _ in range(32):                          # 16 sn normal çalışma (tikler zamanında)
            h.clock.t += 0.5; h.c.stall_guard.tick()
        h.delete(FWD); h.delete(REV)
        self.assertEqual(h.seen.count(LINK_DOWN), 1)

    def test_four_links_burst_all_suppressed(self):
        g_events = []
        clock = Clock()
        applied = []
        g = LinkStallGuard(applied.append, publish=lambda n, p: g_events.append(n), clock=clock)
        clock.t += 14.0; g.tick()
        keys = [("k%d" % i) for i in range(4)]
        for k in keys:
            self.assertTrue(g.on_delete(k, (k, 1), {"x": 1}))
            self.assertTrue(g.on_delete(k, (k, 2), {"x": 1}))
        for k in keys:
            self.assertTrue(g.on_add(k, (k, 1))); self.assertTrue(g.on_add(k, (k, 2)))
            self.assertEqual(g.resolve(k), "suppressed")
        self.assertEqual(applied, [])
        self.assertEqual(g.suppressed, 4)

    def test_tick_measures_lag_only_when_real(self):
        clock = Clock()
        g = LinkStallGuard(lambda d: None, clock=clock)
        for _ in range(5):
            clock.t += 0.5
            self.assertLess(g.tick(), 0.01)
        self.assertFalse(g.suspect())
        clock.t += 14.5
        self.assertTrue(g.suspect())               # duraksama sürerken de şüpheli
        g.tick()
        self.assertAlmostEqual(g.last_stall_s, 14.0, places=1)


if __name__ == "__main__":
    unittest.main()
