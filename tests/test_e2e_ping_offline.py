"""
Aşama 9.8 - uçtan uca ping toplayıcı ve eşleştirici offline testleri.

Buradaki TÜM ping çıktıları ve ölçümler test için ÜRETİLMİŞ SENTETİK
verilerdir; gerçek ölçüm değildir. GNS3/docker/controller gerekmez; ağa
hiçbir şey gönderilmez (çalıştırıcı sahte fonksiyonla değiştirilir).

Çalıştırma (proje kökünden):
    python3 -m unittest -v tests.test_e2e_ping_offline
"""

import csv
import datetime
import hashlib
import json
import os
import shutil
import tempfile
import unittest

from utils import e2e_ping_collector as pc
from utils import e2e_matcher as em
from utils.dataset_collector import COLUMNS as PORT_COLUMNS

UTC = datetime.timezone.utc
T0 = datetime.datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)

BUSYBOX_OK = ("PING 10.0.1.2 (10.0.1.2): 56 data bytes\n"
              "64 bytes from 10.0.1.2: seq=0 ttl=64 time=%s ms\n\n"
              "--- 10.0.1.2 ping statistics ---\n"
              "1 packets transmitted, 1 packets received, 0%% packet loss\n")
IPUTILS_OK = ("PING 10.0.1.2 (10.0.1.2) 56(84) bytes of data.\n"
              "64 bytes from 10.0.1.2: icmp_seq=1 ttl=64 time=%s ms\n")
BUSYBOX_LOSS = ("PING 10.0.1.2 (10.0.1.2): 56 data bytes\n\n"
                "--- 10.0.1.2 ping statistics ---\n"
                "1 packets transmitted, 0 packets received, 100% packet loss\n")
IPUTILS_LOSS = ("--- 10.0.1.2 ping statistics ---\n"
                "1 packets transmitted, 0 received, 100% packet loss, "
                "time 0ms\n")
UNREACH = ("From 10.0.1.1 icmp_seq=1 Destination Host Unreachable\n"
           "1 packets transmitted, 0 received, +1 errors, 100% packet loss\n")


class FakeClock(object):
    def __init__(self):
        self.now = T0
        self.mono = 1000.0

    def __call__(self):
        return self.now

    def monotonic(self):
        return self.mono

    def advance(self, sec):
        self.now += datetime.timedelta(seconds=sec)
        self.mono += sec


def ts(sec):
    return pc.iso(T0 + datetime.timedelta(seconds=sec))


class TmpDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def path(self, name):
        return os.path.join(self.tmp, name)


# ----------------------------------------------------------------------
class ClassifyTests(unittest.TestCase):
    def c(self, rc, out="", err=""):
        return pc.classify_probe(rc, out, err, "10.0.1.2")

    def test_busybox_reply(self):
        st, rtt, _ = self.c(0, BUSYBOX_OK % "1.234")
        self.assertEqual((st, rtt), (pc.REPLY, 1.234))

    def test_iputils_reply_uses_ping_analyzer(self):
        st, rtt, d = self.c(0, IPUTILS_OK % "2.5")
        self.assertEqual((st, rtt, d), (pc.REPLY, 2.5, "iputils"))

    def test_loss_variants(self):
        self.assertEqual(self.c(1, BUSYBOX_LOSS)[0], pc.LOSS)
        self.assertEqual(self.c(1, IPUTILS_LOSS)[0], pc.LOSS)

    def test_unreachable_is_loss_with_detail(self):
        st, rtt, d = self.c(1, UNREACH)
        self.assertEqual((st, rtt, d), (pc.LOSS, None, "unreachable"))

    def test_reply_from_other_host_is_not_reply(self):
        out = "64 bytes from 10.9.9.9: seq=0 ttl=64 time=1.0 ms\n"
        self.assertEqual(self.c(0, out)[0], pc.ERROR)

    def test_measurement_failures_are_error_not_loss(self):
        for rc, out, err in (
                (1, "", "Error response from daemon: No such container: x"),
                (127, "", "not found: docker"),
                (124, "", "docker exec zaman aşımı"),
                (2, "", "ping: bad address 'foo'"),
                (0, "garip çıktı", "")):
            self.assertEqual(self.c(rc, out, err)[0], pc.ERROR, (rc, err))

    def test_no_rtt_without_reply(self):
        self.assertIsNone(self.c(1, BUSYBOX_LOSS)[1])


class CommandTests(unittest.TestCase):
    def test_command_is_fixed_template(self):
        self.assertEqual(pc.build_command("abc123", "10.0.1.2", 1),
                         ["docker", "exec", "abc123", "ping", "-c", "1",
                          "-W", "1", "10.0.1.2"])

    def test_only_exec_ping_never_lifecycle(self):
        cmd = pc.build_command("abc123", "10.0.1.2", 2)
        self.assertEqual(cmd[:2], ["docker", "exec"])
        for forbidden in ("stop", "start", "restart", "kill", "rm", "pause"):
            self.assertNotIn(forbidden, cmd)

    def test_rejects_injection(self):
        for bad in ("a;rm -rf /", "a b", "$(x)", "", "-v", "a/b"):
            with self.assertRaises(ValueError):
                pc.build_command(bad, "10.0.1.2", 1)
        for bad_ip in ("10.0.1.2; ls", "host", "999.1.1.1", ""):
            with self.assertRaises(ValueError):
                pc.build_command("abc", bad_ip, 1)

    def test_gns3_container_lookup(self):
        p = tempfile.NamedTemporaryFile("w", suffix=".gns3", delete=False)
        self.addCleanup(os.remove, p.name)
        json.dump({"topology": {"nodes": [
            {"name": "AlpineLinux-1", "node_type": "docker",
             "properties": {"container_id": "4f530976e91d"}},
            {"name": "PC1", "node_type": "vpcs", "properties": {}}]}}, p)
        p.close()
        self.assertEqual(pc.container_from_gns3(p.name, "AlpineLinux-1"),
                         "4f530976e91d")
        with self.assertRaises(ValueError):
            pc.container_from_gns3(p.name, "PC1")
        with self.assertRaises(ValueError):
            pc.container_from_gns3(p.name, "Yok")


# ----------------------------------------------------------------------
class CollectorTests(TmpDirCase):
    def make(self, outputs, interval=1.0, **kw):
        clock = FakeClock()
        it = iter(outputs)
        calls = []

        def executor(argv, timeout):
            calls.append(list(argv))
            clock.advance(0.01)
            return next(it)

        col = pc.E2EPingCollector(
            self.path("e2e.csv"), "exp1", "abc123", "10.0.1.2",
            interval_sec=interval, executor=executor, clock=clock,
            monotonic=clock.monotonic, sleep=clock.advance, host="testhost",
            run_id="run-A", **kw)
        self.addCleanup(col.close)
        return col, clock, calls

    def rows(self, col):
        col.close()
        with open(col.path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def test_records_rtt_loss_error_with_utc(self):
        col, clock, calls = self.make([
            (0, BUSYBOX_OK % "3.100", ""),
            (1, BUSYBOX_LOSS, ""),
            (127, "", "not found: docker")])
        counts = col.run(count=3)
        self.assertEqual(counts, {pc.REPLY: 1, pc.LOSS: 1, pc.ERROR: 1})
        rows = self.rows(col)
        self.assertEqual([r["status"] for r in rows],
                         ["reply", "loss", "error"])
        self.assertEqual(rows[0]["rtt_ms"], "3.100")
        self.assertEqual(rows[1]["rtt_ms"], "")
        self.assertEqual(rows[2]["rtt_ms"], "")
        for r in rows:
            self.assertTrue(r["t_sent_utc"].endswith("Z"))
            self.assertTrue(r["t_end_utc"] >= r["t_sent_utc"])
            self.assertEqual(r["host"], "testhost")
            self.assertEqual(r["dst_ip"], "10.0.1.2")
        self.assertEqual(len(calls), 3)

    def test_fixed_cadence_no_drift(self):
        col, clock, _ = self.make([(0, BUSYBOX_OK % "1.0", "")] * 4,
                                  interval=2.0)
        col.run(count=4)
        sent = [r["t_sent_utc"] for r in self.rows(col)]
        got = [datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ")
               for s in sent]
        gaps = [(b - a).total_seconds() for a, b in zip(got, got[1:])]
        for g in gaps:
            self.assertAlmostEqual(g, 2.0, places=2)

    def test_duration_stops(self):
        col, clock, _ = self.make([(0, BUSYBOX_OK % "1.0", "")] * 50)
        col.run(duration_sec=5)
        self.assertEqual(sum(col.counts.values()), 5)

    def test_stop_requested_exits_and_flushes(self):
        col, clock, _ = self.make([(0, BUSYBOX_OK % "1.0", "")] * 10)
        col.probe_once()
        col.stop_requested = True
        col.run(count=10)
        self.assertEqual(sum(col.counts.values()), 1)
        self.assertEqual(len(self.rows(col)), 1)

    def test_interval_must_cover_timeout(self):
        with self.assertRaises(ValueError):
            self.make([], interval=0.5, timeout_sec=1)

    def test_existing_file_appended_and_foreign_header_preserved(self):
        col, _, _ = self.make([(0, BUSYBOX_OK % "1.0", "")])
        col.probe_once()
        col.close()
        col2, _, _ = self.make([(0, BUSYBOX_OK % "2.0", "")])
        col2.probe_once()
        self.assertEqual(len(self.rows(col2)), 2)
        foreign = self.path("other.csv")
        with open(foreign, "w") as f:
            f.write("a,b\n1,2\n")
        clock = FakeClock()
        col3 = pc.E2EPingCollector(
            foreign, "exp1", "abc", "10.0.1.2", executor=lambda a, t: (
                0, BUSYBOX_OK % "1.0", ""), clock=clock,
            monotonic=clock.monotonic, sleep=clock.advance)
        self.assertNotEqual(col3.path, foreign)
        self.addCleanup(col3.close)
        col3.close()
        with open(foreign) as f:
            self.assertEqual(f.read(), "a,b\n1,2\n")

    def test_summary_uses_ping_analyzer_stats(self):
        col, _, _ = self.make([(0, BUSYBOX_OK % "2.0", ""),
                               (0, BUSYBOX_OK % "4.0", ""),
                               (1, BUSYBOX_LOSS, ""),
                               (127, "", "not found")])
        col.run(count=4)
        s = col.summary()
        self.assertEqual((s["reply"], s["loss"], s["error"]), (2, 1, 1))
        self.assertAlmostEqual(s["loss_percent"], 100.0 / 3)   # error hariç
        self.assertAlmostEqual(s["rtt"]["ort"], 3.0)

    def test_check_never_pings(self):
        calls = []

        class A(object):
            src_container, gns3_file, src_node = "abc", None, "AlpineLinux-1"
            dst_ip, timeout = "10.0.1.2", 1

        def ex(argv, t):
            calls.append(argv)
            return 0, "true\n", ""
        self.assertEqual(pc.cmd_check(A, executor=ex), 0)
        self.assertEqual(calls[0][:2], ["docker", "inspect"])
        self.assertTrue(all("ping" not in c for c in calls))


# ----------------------------------------------------------------------
def write_ping_csv(path, probes, exp="expA", run="run-A", start_seq=1):
    """probes: [(t_sn, durum, rtt)]"""
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(pc.COLUMNS)
        for i, (t, st, rtt) in enumerate(probes, start_seq):
            w.writerow([run, exp, i, ts(t), ts(t + 0.01), "AlpineLinux-1",
                        "10.0.1.2", st, "" if rtt is None else "%.3f" % rtt,
                        "", "h"])


def port_row(t, interval=5.0, exp="expA", **over):
    row = {c: "" for c in PORT_COLUMNS}
    row.update(timestamp_utc=ts(t), experiment_id=exp, label="NORMAL",
               label_source="annotation:baseline_no_fault", dpid="1",
               dpid_hex="%016x" % 1, port_no="2", port_name="eth0",
               interval_sec="%.3f" % interval, rx_bytes="10")
    row.update(over)
    return row


def write_port_csv(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, PORT_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class MatcherTests(TmpDirCase):
    def run_match(self, port_rows, probes, **kw):
        port, ping, out = (self.path("port.csv"), self.path("ping.csv"),
                           self.path("out.csv"))
        write_port_csv(port, port_rows)
        write_ping_csv(ping, probes)
        summary = em.match_files(port, [ping], out, **kw)
        return read(out), summary

    def steady(self, a, b, step=1.0, rtt=2.0):
        out, t = [], a
        while t < b:
            out.append((t, "reply", rtt))
            t += step
        return out

    def test_full_window_matched_values(self):
        # pencere [5,10): denemeler 5,6,7,8,9; biri kayıp
        probes = self.steady(0, 20)
        probes[7] = (7.0, "loss", None)
        rows, s = self.run_match([port_row(10)], probes)
        r = rows[0]
        self.assertEqual(r["e2e_match"], "matched")
        self.assertEqual(r["e2e_probes"], "5")
        self.assertEqual(r["e2e_loss_percent"], "20.00")
        self.assertEqual(r["latency_ms"], "2.000")     # yalnız yanıtların ort.

    def test_mean_rtt_of_replies_only(self):
        probes = [(5, "reply", 1.0), (6, "reply", 3.0), (7, "loss", None),
                  (8, "reply", 8.0), (9, "reply", 4.0)]
        rows, _ = self.run_match([port_row(10)], probes)
        self.assertEqual(rows[0]["latency_ms"], "4.000")
        self.assertEqual(rows[0]["e2e_loss_percent"], "20.00")

    def test_all_lost_latency_blank_loss_100(self):
        probes = [(t, "loss", None) for t in range(5, 10)]
        rows, _ = self.run_match([port_row(10)], probes)
        self.assertEqual(rows[0]["e2e_match"], "matched")
        self.assertEqual(rows[0]["latency_ms"], "")
        self.assertEqual(rows[0]["e2e_loss_percent"], "100.00")

    def assert_blank(self, row, reason):
        self.assertEqual(row["e2e_match"], reason)
        self.assertEqual(row["latency_ms"], "")
        self.assertEqual(row["e2e_loss_percent"], "")

    def test_no_ping_data_leaves_blank(self):
        rows, _ = self.run_match([port_row(10)], self.steady(100, 120))
        self.assert_blank(rows[0], "too_few_probes")

    def test_too_few_probes(self):
        probes = [(6, "reply", 1.0), (8, "reply", 1.0)]
        rows, _ = self.run_match([port_row(10)], probes)
        self.assert_blank(rows[0], "too_few_probes")

    def test_gap_in_middle_is_not_interpolated(self):
        probes = [(5, "reply", 1.0), (5.5, "reply", 1.0), (6, "reply", 1.0),
                  (9.5, "reply", 1.0)]
        rows, _ = self.run_match([port_row(10)], probes)
        self.assert_blank(rows[0], "coverage_gap")

    def test_edge_not_covered(self):
        # ping verisi pencerenin sonunda bitiyor (son deneme 7 sn)
        probes = [(5, "reply", 1.0), (6, "reply", 1.0), (7, "reply", 1.0)]
        rows, _ = self.run_match([port_row(10)], probes)
        self.assert_blank(rows[0], "coverage_gap")
        # başlangıç kapsanmıyor
        os.remove(self.path("out.csv"))
        probes = [(8, "reply", 1.0), (9, "reply", 1.0), (9.5, "reply", 1.0)]
        rows, _ = self.run_match([port_row(10)], probes)
        self.assert_blank(rows[0], "coverage_gap")

    def test_probe_error_makes_window_unreliable(self):
        probes = self.steady(0, 20)
        probes[8] = (8.0, "error", None)
        rows, _ = self.run_match([port_row(10)], probes)
        self.assert_blank(rows[0], "probe_error")

    def test_window_is_half_open(self):
        # T=10 satırı için t=10.0 denemesi pencere DIŞI; t=5.0 içinde
        probes = [(5, "reply", 1.0), (6, "reply", 1.0), (7, "reply", 1.0),
                  (8, "reply", 1.0), (9, "reply", 1.0), (10, "loss", None)]
        rows, _ = self.run_match([port_row(10)], probes)
        self.assertEqual(rows[0]["e2e_probes"], "5")
        self.assertEqual(rows[0]["e2e_loss_percent"], "0.00")

    def test_other_experiment_not_used(self):
        rows, _ = self.run_match([port_row(10, exp="expB")],
                                 self.steady(0, 20))
        self.assert_blank(rows[0], "no_experiment")

    def test_bad_interval_and_timestamp(self):
        rows, _ = self.run_match(
            [port_row(10, interval_sec=""), port_row(10, interval_sec="0"),
             port_row(10, interval_sec="nan"),
             port_row(10, timestamp_utc="bozuk")], self.steady(0, 20))
        self.assertEqual([r["e2e_match"] for r in rows],
                         ["bad_interval"] * 3 + ["bad_timestamp"])
        for r in rows:
            self.assertEqual((r["latency_ms"], r["e2e_loss_percent"]),
                             ("", ""))

    def test_multiple_runs_in_window_rejected(self):
        port, out = self.path("p.csv"), self.path("o.csv")
        a, b = self.path("a.csv"), self.path("b.csv")
        write_port_csv(port, [port_row(10)])
        write_ping_csv(a, self.steady(5, 7), run="run-A")
        write_ping_csv(b, self.steady(7, 10), run="run-B")
        em.match_files(port, [a, b], out)
        self.assertEqual(read(out)[0]["e2e_match"], "multiple_runs")

    def test_existing_values_never_overwritten(self):
        rows, _ = self.run_match(
            [port_row(10, latency_ms="9.999", e2e_loss_percent="")],
            self.steady(0, 20))
        self.assertEqual(rows[0]["e2e_match"], "existing_value")
        self.assertEqual(rows[0]["latency_ms"], "9.999")
        self.assertEqual(rows[0]["e2e_loss_percent"], "")

    def test_declared_load_and_other_columns_passthrough(self):
        src = port_row(10, declared_load_mbps="12.500000",
                       label="LOAD", rx_bytes="777")
        blank = port_row(15, interval=5.0)
        rows, _ = self.run_match([src, blank], self.steady(0, 30))
        self.assertEqual(rows[0]["declared_load_mbps"], "12.500000")
        self.assertEqual(rows[1]["declared_load_mbps"], "")   # uydurulmaz
        self.assertEqual(rows[0]["label"], "LOAD")
        self.assertEqual(rows[0]["rx_bytes"], "777")

    def test_inputs_untouched_and_output_guarded(self):
        port, ping, out = (self.path("port.csv"), self.path("ping.csv"),
                           self.path("out.csv"))
        write_port_csv(port, [port_row(10)])
        write_ping_csv(ping, self.steady(0, 20))
        h = (sha(port), sha(ping))
        em.match_files(port, [ping], out)
        self.assertEqual((sha(port), sha(ping)), h)
        with self.assertRaises(ValueError):      # var olan çıktı
            em.match_files(port, [ping], out)
        with self.assertRaises(ValueError):      # girdiye yazma
            em.match_files(port, [ping], port)
        self.assertEqual(sha(port), h[0])
        self.assertFalse(os.path.exists(out + ".partial"))

    def test_output_header_extends_original(self):
        rows, _ = self.run_match([port_row(10)], self.steady(0, 20))
        with open(self.path("out.csv")) as f:
            header = f.readline().strip().split(",")
        self.assertEqual(header[:len(PORT_COLUMNS)], list(PORT_COLUMNS))
        self.assertEqual(header[len(PORT_COLUMNS):],
                         ["e2e_probes", "e2e_match"])

    def test_same_value_for_all_ports_in_poll(self):
        rows, _ = self.run_match(
            [port_row(10, port_no="2"), port_row(10, port_no="3")],
            self.steady(0, 20))
        self.assertEqual(rows[0]["latency_ms"], rows[1]["latency_ms"])

    def test_malformed_probe_rows_rejected_not_used(self):
        ping = self.path("ping.csv")
        write_ping_csv(ping, self.steady(0, 20))
        with open(ping, "a", newline="") as f:
            f.write("run-A,expA,99,bozuk,x,n,10.0.1.2,reply,1.0,,h\n"
                    "run-A,expA,98,%s,x,n,10.0.1.2,reply,-5,,h\n" % ts(6)
                    + "run-A,expA,97,%s,x,n,10.0.1.2,loss,3.0,,h\n" % ts(6))
        idx = em.ProbeIndex()
        idx.load(ping)
        self.assertEqual(idx.rows_rejected, 3)
        self.assertEqual(idx.rows_loaded, 20)

    def test_duplicate_probe_rows_counted_once(self):
        ping = self.path("ping.csv")
        write_ping_csv(ping, self.steady(0, 20))
        with open(ping) as f:
            body = f.read().splitlines()
        with open(ping, "a") as f:
            f.write(body[1] + "\n")
        idx = em.ProbeIndex()
        idx.load(ping)
        self.assertEqual(idx.duplicates, 1)

    def test_wrong_ping_header_rejected(self):
        bad = self.path("bad.csv")
        with open(bad, "w") as f:
            f.write("a,b\n1,2\n")
        write_port_csv(self.path("p.csv"), [port_row(10)])
        with self.assertRaises(ValueError):
            em.match_files(self.path("p.csv"), [bad], self.path("o.csv"))

    def test_port_csv_missing_columns_rejected(self):
        with open(self.path("p.csv"), "w") as f:
            f.write("timestamp_utc,experiment_id\nx,y\n")
        write_ping_csv(self.path("ping.csv"), self.steady(0, 5))
        with self.assertRaises(ValueError):
            em.match_files(self.path("p.csv"), [self.path("ping.csv")],
                           self.path("o.csv"))
        self.assertFalse(os.path.exists(self.path("o.csv")))

    def test_end_to_end_collector_to_matcher(self):
        clock = FakeClock()
        outs = [(0, BUSYBOX_OK % "2.0", "")] * 12
        it = iter(outs)

        def ex(argv, t):
            clock.advance(0.01)
            return next(it)
        col = pc.E2EPingCollector(
            self.path("e2e.csv"), "expA", "abc", "10.0.1.2", executor=ex,
            clock=clock, monotonic=clock.monotonic, sleep=clock.advance,
            run_id="r1")
        self.addCleanup(col.close)
        col.run(count=12)
        col.close()
        write_port_csv(self.path("p.csv"), [port_row(10.5)])
        em.match_files(self.path("p.csv"), [self.path("e2e.csv")],
                       self.path("o.csv"))
        r = read(self.path("o.csv"))[0]
        self.assertEqual(r["e2e_match"], "matched")
        self.assertEqual(r["latency_ms"], "2.000")
        self.assertEqual(r["e2e_loss_percent"], "0.00")


# ----------------------------------------------------------------------
class TimeoutHandlingTests(TmpDirCase):
    """Aşama 9.8 düzeltmesi: takılan docker exec ve zamanlama."""

    def make(self, script, interval=1.0, **kw):
        """script: her çağrı için (süre_sn, (rc, out, err))."""
        clock = FakeClock()
        it = iter(script)
        seen = []

        def executor(argv, timeout):
            seen.append(timeout)
            dur, result = next(it)
            clock.advance(dur)
            return result

        col = pc.E2EPingCollector(
            self.path("e2e.csv"), "exp1", "abc123", "10.0.1.2",
            interval_sec=interval, executor=executor, clock=clock,
            monotonic=clock.monotonic, sleep=clock.advance, host="h",
            run_id="run-T", **kw)
        self.addCleanup(col.close)
        return col, clock, seen

    def rows(self, col):
        col.close()
        return read(col.path)

    OK = (0, BUSYBOX_OK % "2.0", "")
    HUNG = (pc.EXEC_TIMEOUT_RC, "", "exec_timeout")

    def test_hard_timeout_is_timeout_plus_grace_not_plus_five(self):
        col, _, seen = self.make([(0.1, self.OK)])
        col.run(count=1)
        self.assertEqual(seen, [2.0])           # 1 (ping -W) + 1 (grace)
        col2, _, seen2 = self.make([(0.1, self.OK)], exec_grace_sec=0.5)
        col2.run(count=1)
        self.assertEqual(seen2, [1.5])

    def test_exec_timeout_is_error_with_explicit_detail_not_loss(self):
        col, _, _ = self.make([(2.0, self.HUNG)])
        col.run(count=1)
        r = self.rows(col)[0]
        self.assertEqual((r["status"], r["rtt_ms"], r["detail"]),
                         ("error", "", "exec_timeout"))
        self.assertEqual(col.counts[pc.LOSS], 0)

    def test_real_loss_still_loss(self):
        col, _, _ = self.make([(1.1, (1, BUSYBOX_LOSS, ""))])
        col.run(count=1)
        self.assertEqual(self.rows(col)[0]["status"], "loss")

    def test_overrun_is_error_even_with_parsable_reply(self):
        col, _, _ = self.make([(16.8, self.OK)])
        col.run(count=1)
        r = self.rows(col)[0]
        self.assertEqual((r["status"], r["rtt_ms"]), ("error", ""))
        self.assertTrue(r["detail"].startswith("exec_overrun"))

    def test_stall_does_not_delay_next_probes_and_skipped_not_recorded(self):
        # 10 slotluk süre: 3. deneme 2 sn takılıp zaman aşımına uğrar
        script = [(0.1, self.OK), (0.1, self.OK), (2.0, self.HUNG)] + \
                 [(0.1, self.OK)] * 20
        col, clock, _ = self.make(script)
        col.run(duration_sec=10)
        rows = self.rows(col)
        t0 = datetime.datetime.strptime(rows[0]["t_sent_utc"],
                                        "%Y-%m-%dT%H:%M:%S.%fZ")
        offs = [round((datetime.datetime.strptime(
            r["t_sent_utc"], "%Y-%m-%dT%H:%M:%S.%fZ") - t0).total_seconds())
            for r in rows]
        # slot 2'de takılma (2 sn) -> slot 3 atlandı, 4'ten itibaren ızgarada
        self.assertEqual(offs, [0, 1, 2, 4, 5, 6, 7, 8, 9])
        self.assertEqual(col.slots_skipped, 1)
        self.assertEqual(len(rows) + col.slots_skipped, 10)
        self.assertEqual([r["status"] for r in rows].count("error"), 1)
        # atlanan slot için uydurma satır yok
        self.assertEqual(sum(col.counts.values()), len(rows))

    def test_normal_loss_probe_slightly_late_is_not_skipped(self):
        script = [(1.1, (1, BUSYBOX_LOSS, ""))] + [(0.1, self.OK)] * 5
        col, _, _ = self.make(script)
        col.run(count=4)
        self.assertEqual(col.slots_skipped, 0)

    def test_about_one_per_second_over_30s_with_one_stall(self):
        script = []
        for i in range(40):
            script.append((2.0, self.HUNG) if i == 14 else (0.1, self.OK))
        col, _, _ = self.make(script)
        col.run(duration_sec=30)
        n = sum(col.counts.values())
        self.assertGreaterEqual(n, 29)
        self.assertEqual(n + col.slots_skipped, 30)

    def test_default_exec_kills_hung_command_quickly(self):
        import time
        t0 = time.monotonic()
        rc, out, err = pc.default_exec(["sleep", "30"], 0.5)
        self.assertLess(time.monotonic() - t0, 3.0)
        self.assertEqual((rc, err), (pc.EXEC_TIMEOUT_RC, "exec_timeout"))

    def test_default_exec_kills_process_group_holding_pipes(self):
        import time
        t0 = time.monotonic()
        rc, _, _ = pc.default_exec(
            ["sh", "-c", "sleep 30 & sleep 30; wait"], 0.5)
        self.assertLess(time.monotonic() - t0, 3.0)
        self.assertEqual(rc, pc.EXEC_TIMEOUT_RC)

    def test_default_exec_normal_and_missing_command(self):
        self.assertEqual(pc.default_exec(["echo", "hi"], 5)[:2], (0, "hi\n"))
        self.assertEqual(pc.default_exec(["/yok/komut"], 5)[0], 127)

    def test_csv_format_unchanged_and_matcher_compatible(self):
        script = [(0.1, self.OK)] * 6 + [(2.0, self.HUNG)] + \
                 [(0.1, self.OK)] * 10
        col, _, _ = self.make(script)
        col.run(duration_sec=14)
        col.close()
        with open(col.path) as f:
            self.assertEqual(f.readline().strip().split(","),
                             list(pc.COLUMNS))
        idx = em.ProbeIndex()
        idx.load(col.path)
        self.assertEqual(idx.rows_rejected, 0)
        self.assertEqual(idx.rows_loaded, sum(col.counts.values()))
        # hata içeren pencere eşleşmeyi reddeder, tahmin edilmez
        probes = [p for p in idx._by_exp["exp1"]]
        err = [p for p in probes if p.status == pc.ERROR][0]
        start = err.t - datetime.timedelta(seconds=2)
        end = err.t + datetime.timedelta(seconds=3)
        reason, lat, loss, _ = em.evaluate_window(
            [p for p in probes if start <= p.t < end], start, end, 3, 2.5)
        self.assertEqual((reason, lat, loss), ("probe_error", None, None))


class RealDatasetUntouchedTests(unittest.TestCase):
    """Gerçek veri setini OKUR (yazmaz); eşleşme olmayınca hiçbir hücre
    doldurulmamalıdır."""
    REAL = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "datasets",
        "stage9_birlesik_etiketli.csv")

    @unittest.skipUnless(os.path.exists(REAL), "veri seti yok")
    def test_no_ping_data_fills_nothing_and_input_unchanged(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        before = sha(self.REAL)
        empty = os.path.join(tmp, "ping.csv")
        write_ping_csv(empty, [])
        out = os.path.join(tmp, "out.csv")
        s = em.match_files(self.REAL, [empty], out)
        self.assertEqual(sha(self.REAL), before)
        rows = read(out)
        self.assertEqual(len(rows), s["rows"])
        self.assertTrue(all(r["latency_ms"] == "" and
                            r["e2e_loss_percent"] == "" and
                            r["declared_load_mbps"] == "" for r in rows))
        self.assertEqual(s["reasons"], {"no_experiment": len(rows)})


if __name__ == "__main__":
    unittest.main()
