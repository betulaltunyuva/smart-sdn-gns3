"""Aşama 10 - DatasetCollector durdurma denetimleri (SDN_DATASET_MAX_SECONDS / STOP_FILE) offline testi.
Mevcut davranış (denetim yok) tests/test_dataset_collector_offline.py ile korunur.
Çalıştırma: python3 -m unittest -v tests.test_dataset_collector_stop_offline"""
import csv
import json
import os
import shutil
import tempfile
import unittest

from utils.event_bus import EventBus, PORT_METRICS
from utils.dataset_collector import DatasetCollector, COLUMNS
from tests.test_dataset_collector_offline import FakeClock

M = {"dpid": 1, "port_no": 2, "name": "eth1", "link_up": True, "admin_up": True, "interval_sec": 5.0,
     "rx_bytes": 1, "tx_bytes": 1, "rx_packets": 1, "tx_packets": 1, "rx_errors": 0, "tx_errors": 0,
     "rx_dropped": 0, "tx_dropped": 0, "rx_bytes_per_sec": 1.0, "tx_bytes_per_sec": 1.0, "rx_mbps": 0.0,
     "tx_mbps": 0.0, "throughput_mbps": 0.0, "rx_pps": 1.0, "tx_pps": 1.0, "packet_rate": 2.0}


class StopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.path = os.path.join(self.tmp, "p.csv")
        self.clk = FakeClock()
        self.bus = EventBus()

    def make(self, **kw):
        c = DatasetCollector(self.bus, path=self.path, experiment_id="v5_x", clock=self.clk, monotonic=lambda: self.clk.mono, **kw)
        self.addCleanup(c.close)
        return c

    def feed(self, n, step=5.0):
        for i in range(n):
            m = dict(M, rx_packets=i)                  # içerik değişsin: kopya sayılmasın
            self.bus.publish(PORT_METRICS, m)
            self.clk.advance(step)

    def rows(self):
        with open(self.path, newline="") as f:
            return list(csv.reader(f))[1:]

    def test_default_unchanged_no_stop_no_sidecar(self):
        c = self.make()
        self.feed(30)
        self.assertEqual(len(self.rows()), 30)
        self.assertIsNone(c.stop_reason)
        self.assertFalse(os.path.exists(self.path + ".session.json"))

    def test_max_seconds_stops_collection_but_not_bus(self):
        c = self.make(max_seconds=60)
        self.feed(30)                                  # 150 sn sürer
        n = len(self.rows())
        self.assertLessEqual(n, 13)
        self.assertEqual(c.stop_reason, "max_seconds")
        self.feed(5)                                   # durdu: artık satır eklenmez, controller yolu etkilenmez
        self.assertEqual(len(self.rows()), n)
        with open(self.path + ".session.json") as f:
            doc = json.load(f)
        self.assertEqual(doc["state"], "stopped")
        self.assertEqual(doc["stop_reason"], "max_seconds")
        self.assertEqual(doc["rows_written"], n)

    def test_stop_file(self):
        stop = os.path.join(self.tmp, "STOP")
        c = self.make(stop_file=stop)
        self.feed(4)
        self.assertEqual(len(self.rows()), 4)
        with open(stop, "w"):
            pass
        self.feed(4)
        self.assertEqual(c.stop_reason, "stop_file")
        self.assertEqual(len(self.rows()), 4)

    def test_from_env(self):
        c = DatasetCollector.from_env(self.bus, environ={"SDN_DATASET": "1", "SDN_DATASET_PATH": self.path,
                                                         "SDN_DATASET_MAX_SECONDS": "30", "SDN_DATASET_STOP_FILE": "/x/STOP"})
        self.addCleanup(c.close)
        self.assertEqual((c.max_seconds, c.stop_file), (30.0, "/x/STOP"))
        c2 = DatasetCollector.from_env(self.bus, environ={"SDN_DATASET": "1", "SDN_DATASET_PATH": self.path + "2"})
        self.addCleanup(c2.close)
        self.assertEqual((c2.max_seconds, c2.stop_file, c2.session_sidecar), (None, None, False))


if __name__ == "__main__":
    unittest.main()
