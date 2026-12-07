"""Aşama 10 - olay günlüğü (EventJournal) offline testi. GNS3/OS-Ken gerekmez.
Çalıştırma: python3 -m unittest -v tests.test_event_journal_offline"""
import copy
import json
import logging
import os
import shutil
import tempfile
import unittest

from utils.event_bus import (EventBus, LINK_FAILURE, LINK_UP, LINK_DOWN, PORT_HEALTH_CHANGED, PORT_STATUS_UPDATE,
                             TOPO_LINK_ADDED, TOPO_LINK_REMOVED)
from utils.event_journal import EventJournal, REQUIRED_EVENTS
from agents.monitoring_agent import MonitoringAgent
from agents.failure_agent import FailureDetectionAgent
from agents.routing_agent import RoutingAgent
from topology.topology_manager import TopologyManager

A, B, C, D = 0x0000a6e4b3448f46, 0x0000ee18eefc3841, 0x00002ee93494ae4b, 0x0000c2e223c3c544
LINKS = {(A, B): (17, 4), (A, C): (4, 6), (C, D): (7, 6), (D, B): (7, 6)}


class Fix(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "ev.jsonl")
        self.log = logging.getLogger("jt-%d" % id(self))
        self.log.setLevel(logging.INFO)
        self.log.propagate = False
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.t = [1796573000.0]

    def clock(self):
        self.t[0] += 0.001
        return self.t[0]

    def journal(self, bus, **kw):
        return EventJournal(bus, self.path, experiment_id="v5_test_t1", logger=self.log, controller_logger=self.log,
                            clock=self.clock, **kw)

    def records(self):
        with open(self.path, encoding="utf-8") as f:
            return [json.loads(l) for l in f if l.strip()]

    def chain(self, journal_first=True, with_journal=True):
        """Gerçek Monitoring+Failure+Routing zinciri (+ topoloji). Journal agentlardan ÖNCE abone olur."""
        bus = EventBus(logger=self.log)
        j = self.journal(bus) if (with_journal and journal_first) else None
        topo = TopologyManager(logger=self.log)
        mon = MonitoringAgent(bus, self.log)
        FailureDetectionAgent(bus, self.log)
        RoutingAgent(bus, topo, self.log)
        if with_journal and not journal_first:
            j = self.journal(bus)
        links = {}
        dp = {}
        for (u, v), (pu, pv) in LINKS.items():
            links[(u, v)] = {"src_dpid": u, "src_port": pu, "dst_dpid": v, "dst_port": pv}
            dp[u] = dp[v] = object()
        topo.sync(dp, links)
        return bus, j, mon, topo, links, dp


class EventJournalTest(Fix):
    def test_required_events_recorded_with_ids_and_experiment(self):
        bus, j, mon, topo, links, dp = self.chain()
        info = links.pop((A, B))
        topo.sync(dp, links)
        bus.publish(LINK_DOWN if False else "TOPO_LINK_REMOVED", dict(info))          # Controller -> Monitoring zinciri
        bus.publish(PORT_HEALTH_CHANGED, {"dpid": A, "port_no": 17, "old_state": "HEALTHY", "new_state": "FAILED",
                                          "reason": "link_down", "drop_ratio": 0.0, "error_ratio": 0.0, "consecutive": 1})
        bus.publish(PORT_HEALTH_CHANGED, {"dpid": A, "port_no": 17, "old_state": "FAILED", "new_state": "HEALTHY",
                                          "reason": "link_up"})
        mon.on_link_added(dict(info))
        # yalnızca log olarak bulunan Recovery olayları (gerçek satır biçimleri)
        self.log.info("[RECOVERY] PATH_ACTIVE trigger=LINK_FAILURE link=0000a6e4b3448f46:17<->0000ee18eefc3841:4 pair=aa<->bb path=[1, 2] flows=8")
        self.log.info("[RECOVERY] FAILBACK_COMPLETE link=0000a6e4b3448f46:17<->0000ee18eefc3841:4 (normal learning forwarding restored)")
        ev = [r["event"] for r in self.records()]
        for name in REQUIRED_EVENTS:
            self.assertIn(name, ev, name)
        recs = {r["event"]: r for r in self.records()}
        down = recs["LINK_DOWN"]
        self.assertEqual((down["src_dpid"], down["src_port"], down["dst_dpid"], down["dst_port"]),
                         ("0000a6e4b3448f46", 17, "0000ee18eefc3841", 4))
        self.assertEqual(recs["PORT_FAILED"]["dpid"], "0000a6e4b3448f46")
        self.assertEqual(recs["PORT_FAILED"]["port"], 17)
        self.assertEqual(recs["FAILBACK_COMPLETE"]["dst_port"], 4)
        self.assertEqual(recs["ALTERNATIVE_PATH"]["detail"]["hop_count"], "3")
        for r in self.records():
            self.assertEqual(r["experiment_id"], "v5_test_t1")
            self.assertTrue(r["t_utc"].endswith("Z") and "T" in r["t_utc"])
            self.assertIsInstance(r["t_epoch"], float)

    def test_order_matches_causality(self):
        bus, j, mon, topo, links, dp = self.chain(journal_first=True)
        info = links.pop((A, B)); topo.sync(dp, links)
        bus.publish("TOPO_LINK_REMOVED", dict(info))
        names = [r["event"] for r in self.records() if r["event"] in ("LINK_DOWN", "LINK_FAILURE")]
        self.assertEqual(names, ["LINK_DOWN", "LINK_FAILURE"])
        seq = [r["seq"] for r in self.records()]
        self.assertEqual(seq, sorted(seq))
        ts = [r["t_epoch"] for r in self.records()]
        self.assertEqual(ts, sorted(ts))

    def test_observer_only_no_mutation_no_extra_publish(self):
        """Aynı senaryo journal'lı ve journal'sız: yayınlanan olaylar ve yükleri BİREBİR aynı."""
        def run(with_journal):
            seen = []
            bus, j, mon, topo, links, dp = self.chain(with_journal=with_journal)
            real_publish = bus.publish
            def spy(name, payload=None):
                seen.append((name, copy.deepcopy(payload)))
                return real_publish(name, payload)
            bus.publish = spy
            info = links.pop((A, B)); topo.sync(dp, links)
            payload = dict(info)
            before = copy.deepcopy(payload)
            bus.publish("TOPO_LINK_REMOVED", payload)
            self.assertEqual(payload, before)                 # payload değişmedi
            bus.publish(PORT_STATUS_UPDATE, {"dpid": A, "ports": [{"port_no": 17, "name": "e", "link_up": True, "admin_up": True}]})
            bus.publish(PORT_STATUS_UPDATE, {"dpid": A, "ports": [{"port_no": 17, "name": "e", "link_up": False, "admin_up": True}]})
            return seen
        if os.path.exists(self.path):
            os.remove(self.path)
        without = run(False)
        with_j = run(True)
        self.assertEqual(without, with_j)
        self.assertTrue(any(r["event"] == "PORT_STATE_CHANGE" for r in self.records()))

    def test_port_state_change_only_on_change(self):
        bus = EventBus()
        self.journal(bus)
        up = {"dpid": A, "ports": [{"port_no": 5, "name": "e", "link_up": True, "admin_up": True}]}
        bus.publish(PORT_STATUS_UPDATE, up)
        bus.publish(PORT_STATUS_UPDATE, up)
        self.assertEqual([r for r in self.records() if r["event"] == "PORT_STATE_CHANGE"], [])   # ilk görüm değişiklik değildir
        bus.publish(PORT_STATUS_UPDATE, {"dpid": A, "ports": [{"port_no": 5, "name": "e", "link_up": False, "admin_up": True}]})
        ch = [r for r in self.records() if r["event"] == "PORT_STATE_CHANGE"]
        self.assertEqual(len(ch), 1)
        self.assertEqual(ch[0]["detail"]["link_up"], [True, False])

    def test_metric_lines_not_formatted(self):
        bus = EventBus()
        self.journal(bus)

        called = []

        class Boom(object):
            def __str__(self):
                called.append(1)
                return "x"
        self.log.info("[MONITORING] METRIC dpid=%s port=%s", Boom(), 1)    # ön süzgeç: biçimlendirme (str) HİÇ çağrılmamalı
        self.assertEqual(called, [])
        self.assertEqual([r["event"] for r in self.records()], ["JOURNAL_START"])

    def test_off_by_default_adds_nothing(self):
        bus = EventBus()
        handlers = list(self.log.handlers)
        self.assertIsNone(EventJournal.from_env(bus, controller_logger=self.log, environ={}))
        self.assertEqual(bus._subscribers, {})
        self.assertEqual(self.log.handlers, handlers)
        j = EventJournal.from_env(bus, controller_logger=self.log, environ={
            "SDN_EVENT_LOG": "1", "SDN_EVENT_LOG_PATH": self.path, "SDN_DATASET_EXPERIMENT": "v5_x_t1"})
        self.assertEqual(j.experiment_id, "v5_x_t1")

    def test_write_errors_disable_without_raising(self):
        bus = EventBus()
        j = self.journal(bus)
        j._file.close()                                    # sonraki yazmalar ValueError verir
        for _ in range(8):
            bus.publish(LINK_UP, {"src_dpid": A, "src_port": 1, "dst_dpid": B, "dst_port": 2})   # istisna yayılmaz
        self.assertTrue(j.disabled)
        self.assertGreaterEqual(j.write_errors, 5)

    def test_append_mode_keeps_previous_session(self):
        bus = EventBus()
        j1 = self.journal(bus); s1 = j1.session_id; j1.close()
        bus2 = EventBus()
        j2 = self.journal(bus2)
        sess = {r["session_id"] for r in self.records()}
        self.assertEqual(sess, {s1, j2.session_id})
        self.assertNotEqual(s1, j2.session_id)

    def test_topology_snapshot_unavailable_is_explicit(self):
        bus = EventBus()
        self.journal(bus, topology_provider=lambda: None)
        snap = [r for r in self.records() if r["event"] == "TOPOLOGY_SNAPSHOT"][0]
        self.assertFalse(snap["detail"]["available"])           # bilinmiyor: 0 switch denmez
        self.assertNotIn("switch_count", snap["detail"])


if __name__ == "__main__":
    unittest.main()
