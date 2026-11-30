"""
Aşama 9.8 - LOAD deney sürücüsü offline testleri.

Tüm docker/Controller/saat davranışı SAHTE bir dünya ile taklit edilir;
GNS3, docker, ağ ve Controller gerekmez, gerçek hiçbir şey çalıştırılmaz.
Üretilen sayılar sentetiktir, gerçek ölçüm değildir.

Çalıştırma (proje kökünden):
    python3 -m unittest -v tests.test_load_experiment_offline
"""

import csv
import datetime
import json
import os
import shutil
import tempfile
import unittest

from utils import dataset_labels as dl
from utils import e2e_ping_collector as pc
from utils import load_experiment as le

UTC = datetime.timezone.utc
T0 = datetime.datetime(2026, 12, 2, 9, 0, 0, tzinfo=UTC)
SRC, DST, DST_IP = "GNS3.AlpineLinux-1.PROJ", "GNS3.AlpineLinux-2.PROJ", \
    "10.0.0.102"
BUSY_OK = "64 bytes from 10.0.0.102: seq=0 ttl=64 time=%s ms\n"


class FakeProc(object):
    def __init__(self, world, kind, rc_when_done=0, dies_at=None):
        self.world, self.kind = world, kind
        self.start = world.mono
        self.rc_when_done = rc_when_done
        self.dies_at = dies_at
        self.killed = False
        self.returncode = None

    def poll(self):
        w = self.world
        if self.returncode is not None:
            return self.returncode
        if self.killed:
            self.returncode = -15
        elif self.dies_at is not None and w.mono >= self.start + self.dies_at:
            self.returncode = self.rc_when_done
        elif self.kind == "sender" and w.mono >= self.start + w.duration:
            self.returncode = self.rc_when_done
        elif self.kind == "receiver" and w.mono >= self.start + w.duration + 20:
            self.returncode = 0
        return self.returncode

    def terminate(self):
        self.killed = True

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return self.poll()


class World(object):
    """Sahte zaman + docker + Controller."""

    def __init__(self, duration=60, real_rate_mbps=2.0, rx_ratio=1.0):
        self.mono = 1000.0
        self.duration = duration
        self.real_rate = real_rate_mbps
        self.rx_ratio = rx_ratio
        self.calls = []
        self.popen_calls = []
        self.sender = None
        self.nc_running = False
        self.edges = 4
        self.state_stale_after = None     # mono eşiği: sonra state bayatlar
        self.edge_drop_at = None
        self.loadavg = 1.0
        self.env = {"SDN_DATASET": "1",
                    "SDN_DATASET_EXPERIMENT": "s98_load_t1",
                    "SDN_DATASET_PATH": None,
                    "SDN_DATASET_LOAD_MBPS": "2.0"}
        self.ping_script = None           # f(call_no) -> (rc,out,err)|None
        self.ping_calls = 0
        self.sender_rc = 0
        self.receiver_dies_at = None
        self.stall_at = None              # (mono_eşiği, ekstra_sn)
        self._stalled = False
        self.stop_hook = None
        self.kills = 0

    # -- zaman ---------------------------------------------------------
    def clock(self):
        return T0 + datetime.timedelta(seconds=self.mono - 1000.0)

    def monotonic(self):
        return self.mono

    def wall(self):
        return self.clock().timestamp()

    def sleep(self, sec):
        self.mono += sec
        if (self.stall_at and not self._stalled
                and self.mono >= 1000.0 + self.stall_at[0]):
            self._stalled = True
            self.mono += self.stall_at[1]
        if self.stop_hook:
            self.stop_hook(self)

    # -- sayaçlar ------------------------------------------------------
    def _tx_bytes(self):
        base = 5000 + int((self.mono - 1000.0) * 100)       # arka plan
        if self.sender is None:
            return base
        end = self.mono
        if self.sender.killed:
            end = min(end, self.sender.kill_time)
        end = min(end, self.sender.start + self.duration)
        return base + int(max(0.0, end - self.sender.start)
                          * self.real_rate * 1e6 / 8)

    def net_dev(self, which):
        tx = self._tx_bytes()
        if which == "A1":
            rx_b, tx_b = 100, tx
        else:
            rx_b, tx_b = int(tx * self.rx_ratio), 100
        return ("Inter-|   Receive\n face |bytes packets errs drop fifo "
                "frame compressed multicast|bytes packets errs drop fifo "
                "colls carrier compressed\n  lo: 0 0 0 0 0 0 0 0 0 0 0 0 0 "
                "0 0 0\n  eth0: %d %d 0 0 0 0 0 0 %d %d 0 0 0 0 0 0\n"
                % (rx_b, rx_b // 1000, tx_b, tx_b // 1000))

    # -- docker --------------------------------------------------------
    def docker(self, argv, timeout):
        self.calls.append(list(argv))
        self.mono += 0.05
        sub = argv[1]
        if sub == "inspect":
            return 0, "true\n", ""
        target = argv[2] if sub == "exec" else None
        which = "A1" if target == SRC else "A2"
        rest = argv[3:]
        if rest[:1] == ["ping"]:
            self.ping_calls += 1
            if self.ping_script:
                r = self.ping_script(self.ping_calls)
                if r is not None:
                    self.mono += 0.05
                    return r
            return 0, BUSY_OK % "5.0", ""
        if rest[:2] == ["ip", "-4"]:
            return 0, "72: eth0 inet %s/24 scope global eth0\n" % DST_IP, ""
        if rest[:2] == ["sh", "-c"] and "pgrep" in rest[2]:
            return (0, "99\n", "") if self.nc_running else (0, "", "")
        if rest[:1] == ["cat"]:
            return 0, self.net_dev(which), ""
        if rest[:2] == ["sh", "-c"] and "pkill" in rest[2]:
            self.kills += 1
            if self.sender is not None and not self.sender.killed:
                self.sender.killed = True
                self.sender.kill_time = self.mono
            return 0, "", ""
        raise AssertionError("beklenmeyen komut: %r" % (argv,))

    def popen(self, argv):
        self.popen_calls.append(list(argv))
        script = " ".join(argv)
        if "head -c" in script:
            p = FakeProc(self, "sender", rc_when_done=self.sender_rc)
            p.kill_time = None
            self.sender = p
            return p
        p = FakeProc(self, "receiver", dies_at=self.receiver_dies_at)
        return p

    # -- Controller ----------------------------------------------------
    def state(self):
        ts = self.wall()
        if self.state_stale_after is not None and \
                self.mono >= 1000.0 + self.state_stale_after:
            ts -= 60
        edges = self.edges
        if self.edge_drop_at is not None and \
                self.mono >= 1000.0 + self.edge_drop_at:
            edges = 3
        return {"timestamp": ts,
                "controller": {"status": "ONLINE", "pid": 4242},
                "switches": [{"connected": True}] * 4,
                "topology": {"edge_count": edges}}

    def environ(self, pid):
        return dict(self.env)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def make(self, world=None, **cfg_kw):
        world = world or World()
        kw = dict(out_dir=self.tmp, stability_sec=3)
        kw.update(cfg_kw)
        cfg = le.Config(SRC, DST, DST_IP, **kw)
        world.duration = cfg.duration
        if world.env["SDN_DATASET_PATH"] is None:
            world.env["SDN_DATASET_PATH"] = cfg.port_csv
        logs = []
        exp = le.LoadExperiment(
            cfg, docker=world.docker, popen=world.popen,
            state_fn=world.state, environ_fn=world.environ,
            loadavg_fn=lambda: world.loadavg, clock=world.clock,
            mono=world.monotonic, sleep=world.sleep, wall=world.wall,
            log=logs.append)
        exp.logs = logs
        if world.stop_hook is None:
            pass
        return exp, world, cfg

    def write_port_csv(self, cfg, throughput=2.0, declared="2.000000"):
        with open(cfg.port_csv, "w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(("experiment_id", "timestamp_utc", "throughput_mbps",
                        "declared_load_mbps", "dpid", "port_no"))
            for i in range(0, 200, 5):
                t = pc.iso(T0 + datetime.timedelta(seconds=i))
                for port in (1, 2):
                    w.writerow((cfg.experiment_id, t, throughput, declared,
                                "1", port))


class ConfigTests(unittest.TestCase):
    def cfg(self, **kw):
        return le.Config(SRC, DST, DST_IP, **kw)

    def test_defaults_match_requested_experiment(self):
        c = self.cfg()
        self.assertEqual((c.experiment_id, c.rate_mbps, c.duration, c.pre,
                          c.post), ("s98_load_t1", 2.0, 60, 15, 15))
        self.assertEqual(c.chunk, 25000)        # 2 Mbps = 25000 B / 0,1 sn

    def test_rejects_unsafe_values(self):
        for kw in ({"rate_mbps": 50}, {"rate_mbps": 0}, {"duration_sec": 4},
                   {"duration_sec": 999}, {"port": 80},
                   {"experiment_id": "a;b"}, {"pre_sec": -1}):
            with self.assertRaises(ValueError, msg=kw):
                self.cfg(**kw)
        with self.assertRaises(ValueError):
            le.Config("a b", DST, DST_IP)
        with self.assertRaises(ValueError):
            le.Config(SRC, DST, "10.0.0.1; ls")

    def test_commands_bounded_and_self_terminating(self):
        c = self.cfg()
        script = c.sender_script()
        self.assertIn("timeout 60", script)
        self.assertIn("head -c 25000 /dev/zero", script)
        self.assertIn(c.marker, script)
        self.assertIn("nc -w 5 10.0.0.102 5001", script)
        self.assertIn("timeout 80 nc -l -p 5001", " ".join(c.receiver_cmd()))
        for k in c.kill_cmds():
            self.assertIn("'[L]OADEXP_", k[-1])   # kendini öldürmez
            self.assertNotIn("kill -9", k[-1])

    def test_only_safe_docker_subcommands_in_templates(self):
        c = self.cfg()
        for argv in [c.sender_cmd(), c.receiver_cmd()] + c.kill_cmds():
            self.assertEqual(argv[:2], ["docker", "exec"])
            self.assertIn(argv[2], (SRC, DST))

    def test_plan_has_all_outputs(self):
        t = self.cfg().plan_text()
        for name in ("e2e_ping_s98_load_t1.csv", "s98_load_t1_sayac.csv",
                     "s98_load_t1_ozet.json", "annotations_s98_load_t1.csv",
                     "s98_load_t1_port.csv"):
            self.assertIn(name, t)


class ZombieTests(Base):
    def test_zombie_nc_is_not_counted_but_live_nc_is(self):
        exp, w, cfg = self.make()
        self.assertEqual(exp._live_nc(SRC), [])
        w.nc_running = True
        self.assertEqual(exp._live_nc(SRC), ["99"])
        self.assertIn("State:.Z", le.LIVE_NC_SCRIPT)   # zombi süzgeci

    def test_unreadable_is_unknown_not_clean(self):
        exp, w, cfg = self.make()
        exp.docker = lambda a, t: (127, "", "x")
        self.assertIsNone(exp._live_nc(SRC))


class ParseTests(unittest.TestCase):
    def test_parse_net_dev(self):
        w = World()
        d = le.parse_net_dev(w.net_dev("A1"))
        self.assertEqual(set(d), {"rx_bytes", "rx_packets", "tx_bytes",
                                  "tx_packets"})
        self.assertIsNone(le.parse_net_dev("yok"))
        self.assertIsNone(le.parse_net_dev("eth0: 1 2"))

    def test_interval_rates(self):
        s = [(0, {"tx_bytes": 0}), (2, {"tx_bytes": 500000}),
             (4, {"tx_bytes": 1000000})]
        r = le.interval_rates(s, "tx_bytes")
        self.assertEqual([round(m, 3) for _, m in r], [2.0, 2.0])


class PreflightTests(Base):
    def status(self, exp):
        res = exp.preflight()
        return [m for s, m in res if s == le.FAIL]

    def test_clean_preflight_passes_and_changes_nothing(self):
        exp, w, _ = self.make()
        self.assertEqual(self.status(exp), [])
        self.assertEqual(w.popen_calls, [])
        for argv in w.calls:       # yalnız salt okunur komutlar
            self.assertIn(argv[1], ("inspect", "exec"))
            self.assertNotIn("pkill", " ".join(argv))
            self.assertNotIn("ping", argv)

    def test_wrong_experiment_env_blocks(self):
        w = World()
        w.env["SDN_DATASET_EXPERIMENT"] = "s98_normal_smoke"
        exp, w, _ = self.make(w)
        self.assertTrue(any("dataset ortamı" in m for m in self.status(exp)))

    def test_wrong_path_or_declared_load_blocks(self):
        w = World()
        w.env["SDN_DATASET_PATH"] = "datasets/s98_normal_smoke_port.csv"
        exp, _, _ = self.make(w)
        self.assertTrue(self.status(exp))
        w2 = World()
        w2.env["SDN_DATASET_LOAD_MBPS"] = "5.0"
        exp2, _, _ = self.make(w2)
        self.assertTrue(self.status(exp2))
        w3 = World()
        del w3.env["SDN_DATASET_LOAD_MBPS"]
        exp3, _, _ = self.make(w3)
        self.assertTrue(self.status(exp3))

    def test_existing_nc_edge_count_loadavg_outputs_block(self):
        w = World()
        w.nc_running = True
        self.assertTrue(self.status(self.make(w)[0]))
        w = World()
        w.edges = 3
        self.assertTrue(self.status(self.make(w)[0]))
        w = World()
        w.loadavg = 9.0
        self.assertTrue(self.status(self.make(w)[0]))
        exp, w, cfg = self.make()
        open(cfg.files["ping"], "w").close()
        self.assertTrue(any("üzerine yazılmaz" in m
                            for m in self.status(exp)))

    def test_stale_state_blocks(self):
        w = World()
        w.state_stale_after = 0
        self.assertTrue(self.status(self.make(w)[0]))

    def test_failed_preflight_starts_nothing(self):
        w = World()
        w.env["SDN_DATASET_EXPERIMENT"] = "baska"
        exp, w, cfg = self.make(w)
        s = exp.run()
        self.assertTrue(s["aborted"])
        self.assertEqual(s["abort_reason"], "preflight_failed")
        self.assertFalse(s["started"])
        self.assertEqual(w.popen_calls, [])
        self.assertEqual(os.listdir(self.tmp), [])


class RunTests(Base):
    def run_ok(self, **world_kw):
        w = World(**world_kw)
        exp, w, cfg = self.make(w)
        self.write_port_csv(cfg)
        return exp, w, cfg, exp.run()

    def test_happy_path(self):
        exp, w, cfg, s = self.run_ok()
        self.assertFalse(s["aborted"], s.get("abort_reason"))
        self.assertTrue(s["load_verified"], s["verdict"])
        self.assertAlmostEqual(s["measured_a1_tx_mbps"], 2.0, delta=0.15)
        self.assertAlmostEqual(s["measured_a2_rx_mbps"], 2.0, delta=0.15)
        self.assertEqual(s["declared_load_mbps"], 2.0)
        self.assertTrue(s["cleanup_no_nc_left"])
        # UTC zamanlar ve sıra
        for k in ("ping_start_utc", "load_start_utc", "load_end_utc",
                  "ping_end_utc"):
            self.assertTrue(s[k].endswith("Z"))
        t = {k: dl.parse_utc(s[k]) for k in ("ping_start_utc",
             "load_start_utc", "load_end_utc", "ping_end_utc")}
        self.assertAlmostEqual((t["load_start_utc"] - t["ping_start_utc"])
                               .total_seconds(), 15, delta=2.5)
        self.assertAlmostEqual((t["load_end_utc"] - t["load_start_utc"])
                               .total_seconds(), 60, delta=2.5)
        self.assertAlmostEqual((t["ping_end_utc"] - t["load_end_utc"])
                               .total_seconds(), 15, delta=2.5)
        # ping her fazda ölçüldü
        for ph, n in (("pre", 15), ("load", 60), ("post", 15)):
            p = s["ping"][ph]
            self.assertAlmostEqual(p["reply"], n, delta=4, msg=ph)
            self.assertEqual((p["loss"], p["error"]), (0, 0))
        self.assertEqual(s["port_stats"]["declared_matches"], True)
        # çıktılar
        for k in ("ping", "counters", "summary", "annotation"):
            self.assertTrue(os.path.exists(cfg.files[k]), k)
        with open(cfg.files["summary"]) as f:
            self.assertEqual(json.load(f)["experiment_id"], "s98_load_t1")

    def test_annotation_is_valid_load_with_measured_note(self):
        exp, w, cfg, s = self.run_ok()
        with open(cfg.files["annotation"], newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 1)
        a = dl.validate_annotation(rows[0])
        self.assertEqual(rows[0]["label"], "LOAD")
        self.assertEqual(rows[0]["evidence_type"], "traffic_generator")
        self.assertEqual(rows[0]["start_utc"], s["load_start_utc"])
        self.assertIn("olculen", rows[0]["evidence_note"])
        self.assertIsNotNone(a)

    def test_commands_used_are_exactly_the_planned_ones(self):
        exp, w, cfg, s = self.run_ok()
        self.assertEqual(w.popen_calls[0], cfg.receiver_cmd())
        self.assertEqual(w.popen_calls[1], cfg.sender_cmd())
        allowed = {"inspect", "exec"}
        for argv in w.calls:
            self.assertEqual(argv[0], "docker")
            self.assertIn(argv[1], allowed)
            if argv[1] == "exec":
                self.assertIn(argv[2], (SRC, DST))
            for bad in ("stop", "restart", "kill", "rm", "pause", "start",
                        "ovs-vsctl", "ovs-ofctl", "ip link", "tc"):
                self.assertNotIn(bad, argv)
        # ping yalnız kaynaktan
        for argv in w.calls:
            if "ping" in argv:
                self.assertEqual(argv[2], SRC)

    def test_counters_csv_has_phases(self):
        exp, w, cfg, s = self.run_ok()
        with open(cfg.files["counters"], newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertGreater(len(rows), 30)
        self.assertEqual({r["phase"] for r in rows} >= {"pre", "load",
                         "load_end"}, True)
        self.assertTrue(all(r["t_utc"].endswith("Z") for r in rows))

    def test_ping_csv_compatible_with_matcher(self):
        from utils import e2e_matcher as em
        exp, w, cfg, s = self.run_ok()
        idx = em.ProbeIndex()
        idx.load(cfg.files["ping"])
        self.assertEqual(idx.rows_rejected, 0)
        self.assertGreater(idx.rows_loaded, 80)

    def test_low_real_rate_not_verified_no_annotation(self):
        exp, w, cfg, s = self.run_ok(real_rate_mbps=0.5)
        self.assertFalse(s["aborted"])
        self.assertFalse(s["load_verified"])
        self.assertFalse(s["verdict"]["rate_within_tolerance"])
        self.assertFalse(os.path.exists(cfg.files["annotation"]))
        self.assertFalse(s["annotation_written"])

    def test_receiver_missing_bytes_not_verified(self):
        exp, w, cfg, s = self.run_ok(rx_ratio=0.5)
        self.assertFalse(s["verdict"]["rx_matches_tx"])
        self.assertFalse(s["load_verified"])

    def test_port_stats_inconsistent_is_reported(self):
        w = World()
        exp, w, cfg = self.make(w)
        self.write_port_csv(cfg, throughput=20.0)
        s = exp.run()
        self.assertFalse(s["verdict"]["port_stats_consistent"])

    def test_missing_port_csv_is_unknown_not_failure(self):
        exp, w, cfg = self.make()
        s = exp.run()
        self.assertIsNone(s["verdict"]["port_stats_consistent"])
        self.assertTrue(s["load_verified"])

    # -- abort senaryoları ---------------------------------------------
    def assert_aborted_cleanly(self, exp, w, cfg, s, reason):
        self.assertTrue(s["aborted"])
        self.assertIn(reason, s["abort_reason"])
        self.assertFalse(s["load_verified"])
        self.assertFalse(os.path.exists(cfg.files["annotation"]))
        self.assertTrue(s["cleanup_no_nc_left"])
        self.assertTrue(os.path.exists(cfg.files["summary"]))
        if w.sender is not None:
            self.assertTrue(w.sender.killed)
            self.assertGreaterEqual(w.kills, 1)

    def test_abort_on_host_stall_during_load(self):
        w = World()
        w.stall_at = (35.0, 9.0)            # yük sırasında 9 sn duraksama
        exp, w, cfg = self.make(w)
        s = exp.run()
        self.assert_aborted_cleanly(exp, w, cfg, s, "host_stall")

    def test_abort_on_edge_count_drop(self):
        w = World()
        w.edge_drop_at = 30.0
        exp, w, cfg = self.make(w)
        s = exp.run()
        self.assert_aborted_cleanly(exp, w, cfg, s, "edge_count")

    def test_abort_on_stale_controller_state(self):
        w = World()
        w.state_stale_after = 30.0
        exp, w, cfg = self.make(w)
        s = exp.run()
        self.assert_aborted_cleanly(exp, w, cfg, s, "bayat")

    def test_abort_on_ping_errors(self):
        w = World()
        w.ping_script = lambda n: ((pc.EXEC_TIMEOUT_RC, "", "exec_timeout")
                                   if n in (30, 31) else None)
        exp, w, cfg = self.make(w)
        s = exp.run()
        self.assert_aborted_cleanly(exp, w, cfg, s, "ping_errors")

    def test_single_ping_error_does_not_abort(self):
        w = World()
        w.ping_script = lambda n: ((pc.EXEC_TIMEOUT_RC, "", "exec_timeout")
                                   if n == 30 else None)
        exp, w, cfg = self.make(w)
        s = exp.run()
        self.assertFalse(s["aborted"])
        self.assertEqual(sum(p["error"] for p in s["ping"].values()), 1)

    def test_abort_on_high_load(self):
        w = World()
        exp, w, cfg = self.make(w)
        calls = {"n": 0}

        def la():
            calls["n"] += 1
            return 1.0 if calls["n"] < 40 else 9.0
        exp.loadavg_fn = la
        s = exp.run()
        self.assert_aborted_cleanly(exp, w, cfg, s, "high_load")

    def test_abort_on_sender_failure(self):
        w = World()
        w.sender_rc = 1
        exp, w, cfg = self.make(w)
        s = exp.run()
        self.assertTrue(s["aborted"])
        self.assertIn("sender_failed", s["abort_reason"])
        self.assertFalse(os.path.exists(cfg.files["annotation"]))

    def test_abort_when_receiver_dies_immediately(self):
        w = World()
        w.receiver_dies_at = 0.0
        exp, w, cfg = self.make(w)
        s = exp.run()
        self.assertTrue(s["aborted"])
        self.assertIn("receiver_failed", s["abort_reason"])
        self.assertIsNone(w.sender)           # yük hiç başlamadı

    def test_operator_stop_is_graceful(self):
        w = World()
        exp, w, cfg = self.make(w)

        def hook(world):
            if world.mono >= 1000.0 + 40:
                exp.stop_requested = True
        w.stop_hook = hook
        s = exp.run()
        self.assert_aborted_cleanly(exp, w, cfg, s, "operator_stop")

    def test_unexpected_exception_aborts_safely(self):
        w = World()
        exp, w, cfg = self.make(w)
        orig = exp._sample

        def boom(phase):
            if w.mono > 1000.0 + 30:
                raise RuntimeError("beklenmedik")
            return orig(phase)
        exp._sample = boom
        s = exp.run()
        self.assert_aborted_cleanly(exp, w, cfg, s, "exception")

    def test_pre_post_zero_still_works(self):
        w = World()
        exp, w, cfg = self.make(w, pre_sec=0, post_sec=0, duration_sec=10)
        s = exp.run()
        self.assertFalse(s["aborted"], s.get("abort_reason"))
        self.assertTrue(s["load_verified"])


class CliTests(Base):
    def test_run_requires_confirm(self):
        self.assertEqual(le.main(["run"]), 2)

    def test_plan_touches_nothing(self):
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = le.main(["plan", "--out-dir", self.tmp])
        self.assertEqual(rc, 0)
        self.assertIn("Gönderici", buf.getvalue())
        self.assertEqual(os.listdir(self.tmp), [])

    def test_resolve_container_requires_exactly_one(self):
        ok = lambda a, t: (0, "GNS3.AlpineLinux-1.P\n", "")
        self.assertEqual(le.resolve_container("AlpineLinux-1", ok),
                         "GNS3.AlpineLinux-1.P")
        two = lambda a, t: (0, "a\nb\n", "")
        with self.assertRaises(ValueError):
            le.resolve_container("AlpineLinux-1", two)
        none = lambda a, t: (0, "", "")
        with self.assertRaises(ValueError):
            le.resolve_container("AlpineLinux-1", none)

    def test_detect_ip(self):
        f = lambda a, t: (0, "72: eth0 inet 10.0.0.102/24 scope global\n", "")
        self.assertEqual(le.detect_ip("c", f), "10.0.0.102")
        with self.assertRaises(ValueError):
            le.detect_ip("c", lambda a, t: (1, "", "x"))


if __name__ == "__main__":
    unittest.main()
