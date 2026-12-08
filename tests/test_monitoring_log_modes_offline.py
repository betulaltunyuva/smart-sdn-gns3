"""
Aşama 10 - MonitoringAgent günlük modları (SDN_METRIC_LOG) offline testi (GNS3/OS-Ken gerekmez).

Doğrulanan: günlük seyreltme PORT_METRICS yayınını, içeriğini, DatasetCollector'ı ve LINK_UP/LINK_DOWN/Failure günlüklerini
ETKİLEMEZ; varsayılan (ayarsız) davranış eskisiyle aynıdır; geçersiz ayar güvenli varsayılana düşer.

Çalıştırma:  python3 -m unittest -v tests.test_monitoring_log_modes_offline
"""
import csv
import json
import logging
import os
import tempfile
import unittest

from agents import MonitoringAgent, FailureDetectionAgent
from agents.monitoring_agent import resolve_metric_log, DEFAULT_SAMPLE_EVERY
from utils.dataset_collector import DatasetCollector
from utils.event_bus import (EventBus, PORT_METRICS, PORT_STATS_UPDATE, PORT_STATUS_UPDATE, TOPO_LINK_ADDED,
                             TOPO_LINK_REMOVED, LINK_DOWN, LINK_FAILURE, LINK_UP)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO = json.load(open(os.path.join(ROOT, "ml", "topology_v4.json"), encoding="utf-8"))
PORTS = {}
for k, p in TOPO["ports"]:
    PORTS.setdefault(int(k, 16), []).append(p)          # 4 dpid, toplam 59 port (canlı topoloji)


class ListHandler(logging.Handler):
    def __init__(self):
        super(ListHandler, self).__init__(logging.DEBUG)
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


def make_logger():
    lg = logging.getLogger("modes.%d" % id(object()))
    lg.setLevel(logging.INFO)
    lg.propagate = False
    h = ListHandler()
    lg.addHandler(h)
    return lg, h


def run(mode=None, every=None, polls=13, down=None, extra=None):
    """polls kez her dpid için sahte PortStats yanıtı yayınlar; (PORT_METRICS listesi, log satırları, ajan, bus) döner."""
    bus = EventBus(logging.getLogger("bus"))
    lg, h = make_logger()
    ag = MonitoringAgent(bus, lg, metric_log=mode, metric_log_every=every)
    got = []
    bus.subscribe(PORT_METRICS, got.append)
    if extra:
        extra(bus, lg)
    for dpid, ports in PORTS.items():
        bus.publish(PORT_STATUS_UPDATE, {"dpid": dpid, "ports": [
            {"port_no": p, "name": "eth%d" % p, "link_up": not (down == (dpid, p)), "admin_up": True} for p in ports]})
    for i in range(polls):
        for dpid, ports in PORTS.items():
            bus.publish(PORT_STATS_UPDATE, {"dpid": dpid, "timestamp": 5.0 * i, "ports": [
                {"port_no": p, "rx_bytes": 1000 * i * p, "tx_bytes": 500 * i * p, "rx_packets": 10 * i, "tx_packets": 5 * i,
                 "rx_errors": 0, "tx_errors": 0, "rx_dropped": 0, "tx_dropped": 0, "duration_sec": 5 * i, "duration_nsec": 0}
                for p in ports]})
    return got, h.msgs, ag, bus


def metric_lines(msgs):
    return [m for m in msgs if m.startswith("[MONITORING] METRIC dpid=")]


def summaries(msgs):
    return [m for m in msgs if m.startswith("[MONITORING] POLL_SUMMARY ")]


class ModesTest(unittest.TestCase):
    N_PORTS = sum(len(v) for v in PORTS.values())

    def test_topology_fixture(self):
        self.assertEqual((len(PORTS), self.N_PORTS), (4, 59))

    def test_default_is_unchanged_full_logging(self):
        got, msgs, ag, _ = run()
        self.assertEqual(ag.metric_log, "full")
        self.assertEqual(len(metric_lines(msgs)), self.N_PORTS * 12)       # ilk poll baseline
        self.assertFalse(summaries(msgs))
        self.assertEqual(len(got), self.N_PORTS * 12)
        self.assertFalse([m for m in msgs if "METRIC_LOG" in m])           # varsayılanda ek satır yok

    def test_port_metrics_identical_in_every_mode(self):
        base, _, _, _ = run("full")
        for mode in ("sampled", "summary", "off"):
            got, msgs, ag, _ = run(mode, 5)
            self.assertEqual(got, base, mode)                              # içerik de aynı (CatBoost girdisi)
            self.assertEqual(len(got), self.N_PORTS * 12)

    def test_off_has_no_periodic_lines_but_keeps_baseline_and_mode_notice(self):
        got, msgs, ag, _ = run("off")
        self.assertFalse(metric_lines(msgs) or summaries(msgs))
        self.assertEqual(len([m for m in msgs if m.startswith("[MONITORING] METRIC_BASELINE")]), 4)
        self.assertTrue([m for m in msgs if "METRIC_LOG mode=off" in m])
        self.assertEqual(ag.metric_lines_suppressed, self.N_PORTS * 12)

    def test_summary_mode_one_line_per_dpid_poll(self):
        _, msgs, _, _ = run("summary")
        self.assertEqual(len(summaries(msgs)), 4 * 12)
        self.assertFalse(metric_lines(msgs))
        self.assertIn("ports=15", summaries(msgs)[0] + summaries(msgs)[1] + summaries(msgs)[2] + summaries(msgs)[3])

    def test_sampled_mode_details_every_n_polls(self):
        _, msgs, _, _ = run("sampled", 5, polls=13)
        # poll indeksleri (dpid başına, baseline dahil 0..12): 0,5,10 ayrıntılı; poll 0 baseline -> satır yok => 5 ve 10
        self.assertEqual(len(metric_lines(msgs)), self.N_PORTS * 2)
        self.assertEqual(len(summaries(msgs)), 4 * 12)

    def test_non_up_port_always_logged_in_sampled_and_summary(self):
        dpid = next(iter(PORTS)); port = PORTS[dpid][0]
        for mode in ("sampled", "summary"):
            _, msgs, _, _ = run(mode, 1000, down=(dpid, port))
            down = [m for m in metric_lines(msgs) if "status=DOWN" in m and ("port=%d " % port) in m]
            self.assertEqual(len(down), 12, mode)
            self.assertTrue([m for m in summaries(msgs) if "down=1" in m], mode)

    def test_invalid_settings_fall_back_safely(self):
        self.assertEqual(resolve_metric_log("bogus", "x", {})[:2], ("full", DEFAULT_SAMPLE_EVERY))
        self.assertIsNotNone(resolve_metric_log("bogus", None, {})[2])
        self.assertEqual(resolve_metric_log(None, "0", {})[1], DEFAULT_SAMPLE_EVERY)
        self.assertEqual(resolve_metric_log(None, None, {"SDN_METRIC_LOG": "OFF", "SDN_METRIC_LOG_EVERY": "7"})[:2], ("off", 7))
        _, msgs, ag, _ = run("bogus")
        self.assertEqual(ag.metric_log, "full")
        self.assertTrue([m for m in msgs if "tanınmıyor" in m])

    def test_env_is_read_when_no_argument(self):
        old = os.environ.get("SDN_METRIC_LOG")
        os.environ["SDN_METRIC_LOG"] = "summary"
        try:
            self.assertEqual(MonitoringAgent(EventBus(), make_logger()[0]).metric_log, "summary")
        finally:
            if old is None:
                os.environ.pop("SDN_METRIC_LOG", None)
            else:
                os.environ["SDN_METRIC_LOG"] = old

    def test_link_events_and_failure_still_logged_with_logging_off(self):
        def extra(bus, lg):
            FailureDetectionAgent(bus, lg)
        got, msgs, _, bus = run("off", extra=extra)
        link = {"src_dpid": 0x2ee93494ae4b, "src_port": 6, "dst_dpid": 0xc2e223c3c544, "dst_port": 7}
        evs = []
        for ev in (LINK_DOWN, LINK_FAILURE, LINK_UP):
            bus.subscribe(ev, lambda p, ev=ev: evs.append(ev))
        bus.publish(TOPO_LINK_REMOVED, dict(link))
        bus.publish(TOPO_LINK_ADDED, dict(link))
        text = "\n".join(msgs)
        self.assertIn("[MONITORING] LINK_DOWN detected", text)
        self.assertIn("[MONITORING] LINK_UP detected", text)
        self.assertIn("[FAILURE] LINK_FAILURE confirmed", text)
        self.assertEqual(set(evs[:2]), {LINK_DOWN, LINK_FAILURE})

    def test_dataset_collector_still_receives_all_metrics_when_logging_off(self):
        d = tempfile.mkdtemp()
        out = {}
        for mode in ("full", "off"):
            path = os.path.join(d, mode + ".csv")

            def extra(bus, lg, path=path):
                c = DatasetCollector(bus, path=path, experiment_id="e", label="NORMAL", logger=lg)
                out[mode + "_c"] = c
            run(mode, extra=extra)
            out[mode + "_c"].close()
            out[mode] = list(csv.DictReader(open(path)))
        self.assertTrue(out["off"])
        self.assertEqual(len(out["off"]), len(out["full"]))
        strip = lambda rows: [{k: v for k, v in r.items() if k != "timestamp_utc"} for r in rows]
        self.assertEqual(strip(out["off"]), strip(out["full"]))

    def test_runtime_state_treats_poll_summary_as_noise(self):
        from utils import runtime_state
        self.assertTrue("[MONITORING] POLL_SUMMARY dpid=1".startswith(runtime_state._NOISY_PREFIXES))
        self.assertTrue("[MONITORING] METRIC dpid=1".startswith(runtime_state._NOISY_PREFIXES))
        self.assertFalse("[MONITORING] LINK_DOWN detected".startswith(runtime_state._NOISY_PREFIXES))


if __name__ == "__main__":
    unittest.main()
