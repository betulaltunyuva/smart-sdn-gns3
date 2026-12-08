"""Aşama 10 - gözlemci kurulumu ve Controller davranışının korunması (offline; os_ken uygulaması BAŞLATILMAZ).
Çalıştırma: python3 -m unittest -v tests.test_observability_offline"""
import logging
import os
import re
import shutil
import tempfile
import unittest

from utils.event_bus import EventBus
from utils import observability

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Stub(object):
    def __init__(self):
        self.event_bus = EventBus()
        self.logger = logging.getLogger("obs-stub")
        self.datapaths = {0xa6e4: object(), 0xee18: object()}
        self.links = {(1, 2): {"src_dpid": 0xa6e4, "src_port": 17, "dst_dpid": 0xee18, "dst_port": 4}}


class ObservabilityTest(unittest.TestCase):
    def test_disabled_by_default_changes_nothing(self):
        c = Stub()
        handlers = list(c.logger.handlers)
        env = {k: os.environ.pop(k) for k in ("SDN_EVENT_LOG", "SDN_LINK_TELEMETRY") if k in os.environ}
        try:
            self.assertEqual(observability.install(c), (None, None))
        finally:
            os.environ.update(env)
        self.assertEqual(c.event_bus._subscribers, {})
        self.assertEqual(c.logger.handlers, handlers)

    def test_enabled_installs_both_and_reads_topology_read_only(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        c = Stub()
        old = {k: os.environ.get(k) for k in ("SDN_EVENT_LOG", "SDN_LINK_TELEMETRY", "SDN_EVENT_LOG_PATH", "SDN_LINK_TELEMETRY_PATH", "SDN_DATASET_EXPERIMENT")}
        os.environ.update({"SDN_EVENT_LOG": "1", "SDN_LINK_TELEMETRY": "1", "SDN_DATASET_EXPERIMENT": "v5_obs_t1",
                           "SDN_EVENT_LOG_PATH": os.path.join(tmp, "e.jsonl"), "SDN_LINK_TELEMETRY_PATH": os.path.join(tmp, "l.jsonl")})
        try:
            j, t = observability.install(c)
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.addCleanup(j.close)
        self.addCleanup(t.close)
        self.assertEqual(j.experiment_id, "v5_obs_t1")
        snap = observability.topology_provider(c)()
        self.assertEqual(snap["switches"], ["000000000000a6e4", "000000000000ee18"])
        self.assertEqual(len(snap["links"]), 1)
        self.assertEqual(len(c.links), 1)                      # kaynak sözlük değişmedi

    def test_lldp_provider_none_when_service_missing(self):
        self.assertIsNone(observability.lldp_provider()())      # os_ken 'switches' servisi çalışmıyor -> None (uydurma yok)

    def test_controller_wiring_is_before_agents_and_guarded(self):
        """Kaynak düzeyi koruma: gözlemciler agentlardan ÖNCE kurulur, try/except içindedir ve import isteğe bağlıdır."""
        with open(os.path.join(ROOT, "controller", "sdn_controller.py"), encoding="utf-8") as f:
            src = f.read()
        i_obs = src.index("observability.install(self)")
        i_mon = src.index("self.monitoring_agent = MonitoringAgent(")
        self.assertLess(i_obs, i_mon)
        self.assertRegex(src[i_obs - 200:i_obs + 200], r"try:")
        self.assertIn("observability = None", src)
        # agent/routing/recovery kurulum satırlarına dokunulmadı
        for needle in ("RoutingAgent(self.event_bus, self.topology", "RecoveryAgent(", "FailureDetectionAgent(self.event_bus"):
            self.assertIn(needle, src)


if __name__ == "__main__":
    unittest.main()
