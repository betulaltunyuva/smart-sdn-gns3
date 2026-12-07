"""Aşama 10 - bağlantı telemetrisi (LinkTelemetry) offline testi. Çalıştırma: python3 -m unittest -v tests.test_link_telemetry_offline"""
import json
import logging
import os
import shutil
import tempfile
import unittest

from utils.event_bus import EventBus, PORT_METRICS, TIMER_TICK, TOPO_LINK_ADDED
from utils.link_telemetry import LinkTelemetry
from tests.synth_ring import SynthRing


class Clk(object):
    t = 1796573000.0


class LinkTelemetryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.path = os.path.join(self.tmp, "lt.jsonl")
        self.ring = SynthRing(dead_from_cycle=6, dead_link=0)
        self.bus = EventBus()
        self.up = [{"src_dpid": int(a[0], 16), "src_port": a[1], "dst_dpid": int(b[0], 16), "dst_port": b[1]} for a, b in self.ring.links]
        self.lldp = None
        self.now = [1796573000.0]
        self.lt = LinkTelemetry(self.bus, self.path, lambda: list(self.up), experiment_id="v5_t",
                                lldp_provider=lambda: self.lldp, logger=logging.getLogger("lt"),
                                clock=lambda: self.now[0], monotonic=lambda: self.now[0] - 1796000000.0)

    def tearDown(self):
        self.lt.close()

    def recs(self, link_idx=None):
        with open(self.path, encoding="utf-8") as f:
            out = [json.loads(l) for l in f]
        return out if link_idx is None else [r for r in out if r["link_id"].startswith("%s:%d<->" % (
            "%016x" % int(self.ring.links[link_idx][0][0], 16), self.ring.links[link_idx][0][1]))]

    def cycle(self, drop_ports=()):
        self.now[0] += 5.0
        for m in self.ring.step():
            if (("%016x" % m["dpid"])[-4:], m["port_no"]) not in drop_ports:
                self.bus.publish(PORT_METRICS, m)
        self.now[0] += 0.5
        self.bus.publish(TIMER_TICK, {"now": self.now[0]})

    def test_mismatch_and_unreceived_formulas(self):
        for _ in range(12):
            self.cycle()
            if self.ring.cycle == 6:                      # bağlantı 0 kalkar
                self.up = self.up[1:]
        r0 = self.recs(0)
        healthy, dead = r0[3], r0[-1]
        self.assertEqual(healthy["mismatch_pps"], 0.0)
        self.assertEqual(healthy["unreceived_pkts_15s"], 0)
        # ölü bağlantı: her uç döngüde 1 LLDP paketi yollar, karşıdan alım yok -> |tx-rx| = 0.2 pps/yön
        self.assertAlmostEqual(dead["mismatch_pps"], 0.4, places=3)
        self.assertGreater(dead["mismatch_ratio"], 0)
        self.assertEqual(dead["unreceived_pkts_15s"], 6)   # 3 döngü x 2 yön x 1 paket
        self.assertEqual(dead["topology_state"], "down")   # kalkan bağlantı İZLENMEYE DEVAM EDER
        self.assertEqual(healthy["topology_state"], "up")

    def test_missing_and_stale_are_null_not_zero(self):
        for _ in range(5):
            self.cycle()
        a = self.ring.links[1][0]
        for _ in range(3):                                # bağlantı 1'in bir ucu artık metrik göndermiyor
            self.cycle(drop_ports=[a])
        last = self.recs(1)[-1]
        self.assertIsNone(last["mismatch_pps"])
        self.assertIsNone(last["unreceived_pkts_15s"])
        self.assertTrue(any(q.startswith("stale_") for q in last["quality"]), last["quality"])
        self.assertNotEqual(last["a"]["rx_packets"], 0)

    def test_no_history_and_counter_reset_flagged(self):
        self.cycle()
        first = self.recs(0)[-1]
        self.assertIsNone(first["unreceived_pkts_15s"])
        self.assertIn("no_history_15s", first["quality"])
        for _ in range(5):
            self.cycle()
        for p in self.ring.c:                              # tüm sayaçlar sıfırlandı (switch yeniden başladı)
            self.ring.c[p] = {"rx": 0, "tx": 0}
        self.cycle()
        self.assertIsNone(self.recs(0)[-1]["unreceived_pkts_15s"])
        self.assertIn("counter_reset", self.recs(0)[-1]["quality"])

    def test_lldp_unavailable_vs_present(self):
        self.cycle()
        self.assertIn("lldp_unavailable", self.recs(0)[-1]["quality"])
        self.assertEqual(self.recs(0)[-1]["lldp_age_s"], {"a_to_b": None, "b_to_a": None})
        a, b = self.ring.links[0]
        self.lldp = {(int(a[0], 16), a[1], int(b[0], 16), b[1]): self.now[0] - 3.0}
        self.cycle()
        r = self.recs(0)[-1]
        self.assertAlmostEqual(r["lldp_age_s"]["a_to_b"], 8.5, places=2)   # 3 sn + sonraki döngü 5,5 sn
        self.assertIsNone(r["lldp_age_s"]["b_to_a"])        # listede yok: bilinmiyor (0 değil)

    def test_off_by_default_and_observer_only(self):
        bus = EventBus()
        self.assertIsNone(LinkTelemetry.from_env(bus, lambda: [], environ={}))
        self.assertEqual(bus._subscribers, {})
        before = dict(self.bus._subscribers)
        pubs = []
        real = self.bus.publish
        self.bus.publish = lambda n, p=None: (pubs.append(n), real(n, p))[1]
        self.cycle()
        self.assertEqual(sorted(set(pubs)), [PORT_METRICS, TIMER_TICK])   # kendisi hiçbir olay yayınlamadı


if __name__ == "__main__":
    unittest.main()
