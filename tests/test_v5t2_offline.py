"""v5_fail_load_t2 yardımcı araçları — ÇEVRİMDIŞI testler (GNS3/Docker/Controller gerekmez; hiçbir süreç başlatılmaz).
Çalıştırma: python3 -m pytest -q tests/test_v5t2_offline.py"""
import csv
import datetime
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "deneyler", "v5_fail_load_t2"))
sys.path.insert(0, ROOT)
import v5t2 as V                                       # noqa: E402
from utils import experiment_record as ER              # noqa: E402

T0 = datetime.datetime(2026, 12, 8, 12, 0, 0, tzinfo=datetime.timezone.utc).timestamp()
TOPO = json.load(open(os.path.join(ROOT, "ml", "topology_v4.json"), encoding="utf-8"))
PORTS = [(k, p) for k, p in TOPO["ports"]]
iso = lambda t: ER.iso(datetime.datetime.fromtimestamp(t, datetime.timezone.utc))


def full(s):
    return "000000000000" + s


class IdTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.sf = os.path.join(self.d, "run", "s.session")
        self.ef = os.path.join(self.d, "env.sh")
        self.er = os.path.join(self.d, "manual_runs")

    def test_constants_match_static_topology(self):
        links = {frozenset({(a[0], a[1]), (b[0], b[1])}) for a, b in TOPO["links"]}
        self.assertEqual(links, V.LINKS)
        self.assertEqual({k for k, _ in TOPO["ports"]}, V.SWITCHES)
        self.assertIn(V.CUT, V.LINKS)

    def test_commands_cover_requirements(self):
        self.assertIn("timeout %d " % V.LOAD_SECONDS, V.cmd_text("client"))
        self.assertGreaterEqual(V.LOAD_SECONDS, 200)
        self.assertGreater(V.PING_COUNT, V.LOAD_START_AFTER_PING + V.LOAD_SECONDS + 30)     # ping tüm deneyi + ≥30 sn kuyruk
        self.assertIn("wc -c", V.cmd_text("server"))

    def test_missing_or_empty_id_stops(self):
        with self.assertRaises(SystemExit):
            V.get_id(self.sf, self.er)
        os.makedirs(os.path.dirname(self.sf))
        open(self.sf, "w").write("\n")
        with self.assertRaises(SystemExit):
            V.get_id(self.sf, self.er)
        open(self.sf, "w").write("baska_deney_1\n")
        with self.assertRaises(SystemExit):
            V.get_id(self.sf, self.er)

    def test_new_creates_session_and_controller_env_and_blocks_reuse(self):
        exp = V.cmd_new(self.sf, self.ef, self.er, stamp="20261208T120000Z")
        self.assertEqual(exp, "v5_fail_load_t2_20261208T120000Z")
        self.assertEqual(V.get_id(self.sf, self.er, environ={}), exp)
        self.assertEqual(ER.load_meta(os.path.join(self.er, exp))["type"], "FAILURE")
        with self.assertRaises(SystemExit):
            V.cmd_new(self.sf, self.ef, self.er)                               # üzerine yazma yok
        with self.assertRaises(SystemExit):
            V.get_id(self.sf, self.er, environ={"V5T2_ID": "v5_fail_load_t2_baska"})   # çelişen ortam değişkeni
        env = open(self.ef).read()
        for k in ("SDN_DATASET", "SDN_DATASET_EXPERIMENT", "SDN_DATASET_PATH", "SDN_DATASET_STOP_FILE", "SDN_DATASET_SESSION", "SDN_EVENT_LOG",
                  "SDN_EVENT_LOG_PATH", "SDN_LINK_TELEMETRY", "SDN_LINK_TELEMETRY_PATH", "SDN_AI_AGENT", "SDN_METRIC_LOG", "SDN_AI_LOG"):
            self.assertIn("export %s=" % k, env)
        self.assertIn("SDN_DATASET_EXPERIMENT='%s'" % exp, env)
        # her değişken gerçekten kaynakta okunuyor
        src = ""
        for p in ("utils/dataset_collector.py", "utils/observability.py", "utils/event_journal.py", "utils/link_telemetry.py", "utils/ai_bridge.py",
                  "agents/monitoring_agent.py", "ai_service/run_ai_agent.py", "start_ai_agent.sh"):
            try:
                src += open(os.path.join(ROOT, p), encoding="utf-8").read()
            except OSError:
                pass
        for k in ("SDN_DATASET_EXPERIMENT", "SDN_DATASET_PATH", "SDN_DATASET_STOP_FILE", "SDN_DATASET_SESSION", "SDN_EVENT_LOG", "SDN_EVENT_LOG_PATH",
                  "SDN_LINK_TELEMETRY", "SDN_LINK_TELEMETRY_PATH", "SDN_AI_AGENT", "SDN_METRIC_LOG", "SDN_AI_LOG"):
            self.assertIn(k, src, k)


def fake_proc(base, exp, pid=4242, extra=None, er=None, agent_log=None):
    os.makedirs(os.path.join(base, str(pid)))
    env = {"SDN_DATASET": "1", "SDN_DATASET_EXPERIMENT": exp, "SDN_EVENT_LOG": "1", "SDN_LINK_TELEMETRY": "1",
           "SDN_DATASET_STOP_FILE": "/tmp/%s.STOP" % exp, "SDN_AI_AGENT": "shadow", "SDN_METRIC_LOG": "full"}
    if er:
        env.update(dict(ER.controller_env(exp, root=er)))
    env.update(extra or {})
    if agent_log:                                            # CatBoost Agent süreci (run_ai_agent.py) ve SDN_AI_LOG ortamı
        os.makedirs(os.path.join(base, "4343"))
        open(os.path.join(base, "4343", "cmdline"), "wb").write(b"ml/.venv/bin/python\0ai_service/run_ai_agent.py\0")
        open(os.path.join(base, "4343", "environ"), "wb").write(b"SDN_AI_LOG=" + agent_log.encode() + b"\0")
    open(os.path.join(base, str(pid), "cmdline"), "wb").write(b"/usr/bin/python3\0/usr/bin/osken-manager\0--observe-links\0controller/sdn_controller.py\0")
    open(os.path.join(base, str(pid), "environ"), "wb").write(b"\0".join(("%s=%s" % kv).encode() for kv in env.items()) + b"\0")
    return pid


def good_state(now, pid=4242):
    sw = [{"dpid": full(s), "connected": True, "health": "HEALTHY"} for s in sorted(V.SWITCHES)]
    lk = [{"a": full(a[0]), "a_port": a[1], "b": full(b[0]), "b_port": b[1], "status": "UP"} for a, b in (tuple(sorted(l)) for l in V.LINKS)]
    hosts = [{"mac": m, "dpid": full(d), "port": p} for m, (d, p) in V.HOSTS.items()]
    return {"timestamp": now, "controller": {"status": "ONLINE", "pid": pid, "uptime_sec": 300}, "switches": sw, "links": lk,
            "failed_links": 0, "recovery": {"hosts": hosts}}


class PreflightTests(unittest.TestCase):
    def build(self, **over):
        self.d = tempfile.mkdtemp()
        self.er = os.path.join(self.d, "mr"); self.raw = os.path.join(self.er, "_raw"); os.makedirs(self.raw)
        self.exp = V.cmd_new(os.path.join(self.d, "s"), os.path.join(self.d, "e"), self.er, stamp="20261208T120000Z")
        self.proc = os.path.join(self.d, "proc"); os.makedirs(self.proc)
        self.ai_path = os.path.join(self.d, "ai.jsonl")
        fake_proc(self.proc, over.get("env_id", self.exp), er=self.er, agent_log=over.get("agent_log", self.ai_path),
                  extra=over.get("env_extra"))
        now = 1_000_000.0
        st = good_state(now)
        for f in over.get("mut", []):
            f(st)
        self.sp = os.path.join(self.d, "state.json"); json.dump(st, open(self.sp, "w"))
        self.files = {"csv": os.path.join(self.raw, self.exp + "_port.csv"), "ev": os.path.join(self.raw, self.exp + ".events.jsonl"),
                      "lt": os.path.join(self.raw, self.exp + ".link_telemetry.jsonl"), "ai": os.path.join(self.d, "ai.jsonl")}
        for p in self.files.values():
            open(p, "w").write("")
        json.dump({"state": "running", "experiment_id": self.exp}, open(self.files["csv"] + ".session.json", "w"))
        evs = [{"event": "JOURNAL_START", "experiment_id": self.exp, "t_epoch": now - 200},
               {"event": "TOPOLOGY_SNAPSHOT", "experiment_id": self.exp, "t_epoch": now - 100, "detail": {"switch_count": 4, "link_count": 4}},
               {"event": "LINK_UP", "experiment_id": self.exp, "t_epoch": now - 190}]
        if over.get("old_bad"):                          # eski (pencere dışı) kesinti: engellememeli
            evs.insert(1, {"event": "LINK_DOWN", "experiment_id": self.exp, "t_epoch": now - 5000})
            evs.insert(2, {"event": "LINK_FAILURE", "experiment_id": self.exp, "t_epoch": now - 5000})
        if over.get("recent_bad"):                       # son 120 sn içinde kesinti: engellemeli
            evs.append({"event": "LINK_DOWN", "experiment_id": self.exp, "t_epoch": now - over["recent_bad"]})
        open(self.files["ev"], "w").write("\n".join(json.dumps(e) for e in evs) + "\n")
        lts = []
        for lid in ("a", "b", "c", "d"):
            for k in range(0, 140, 5):
                tt = now - 140 + k
                if over.get("lt_gap") and lid == "a" and now - 90 < tt < now - 50:
                    continue
                lts.append({"kind": "LINK", "link_id": lid, "t_epoch": tt, "topology_state": "up"})
        open(self.files["lt"], "w").write("\n".join(json.dumps(e) for e in lts) + "\n")
        self.ping_loss = over.get("loss", "0")
        if over.get("used_file"):
            open(os.path.join(self.er, self.exp, over["used_file"]), "w").write("{}")
        self.missing_tools = over.get("missing", ())

        def runner(cmd, timeout=15):
            j = " ".join(cmd)
            if "ps --format" in j:
                return 0, "GNS3.AlpineLinux-1.x\nGNS3.AlpineLinux-2.x\nGNS3.OpenvSwitch-1.x\n"
            if " ping -c 4" in j:
                return 0, "4 packets transmitted, 4 received, %s%% packet loss\n" % self.ping_loss
            if "command -v" in j:        # araç başına döngü; MISSING_TOOLS ile eksik araç simüle edilir
                tl = j.split("for t in ")[1].split(";")[0].split()
                miss = getattr(self, "missing_tools", ())
                return 0, "".join("%s=%s\n" % (t, "MISSING" if t in miss else "/bin/" + t) for t in tl)
            if "pidof" in j:
                return 0, ""
            return 0, ""

        def sleep(s):
            if s > 3:                                   # büyüme beklemesi: dosyalar büyür
                open(self.files["csv"], "a").write("x\n" * 60)
                open(self.files["lt"], "a").write("x\n" * 8)
                open(self.files["ai"], "a").write("y" * 100)
        return V.preflight(self.exp, self.er, self.raw, self.sp, self.proc, runner, sleep, lambda: now, ai_log=self.files["ai"], environ={})

    def names(self, c, st="FAIL"):
        return [n for n, s, _ in c.items if s == st]

    def test_all_good(self):
        c = self.build()
        self.assertEqual(self.names(c), [], c.items)

    def test_three_links_fails(self):
        c = self.build(mut=[lambda st: st["links"].pop()])
        self.assertTrue(any("4 bağlantı" in n for n in self.names(c)))

    def test_missing_host_fails(self):
        c = self.build(mut=[lambda st: st["recovery"]["hosts"].pop()])
        self.assertTrue(any("2 bilinen host" in n for n in self.names(c)))

    def test_old_events_do_not_block(self):
        c = self.build(old_bad=True)
        self.assertEqual(self.names(c), [], c.items)

    def test_recent_link_down_blocks(self):
        c = self.build(recent_bad=60)
        self.assertTrue(any("yeni LINK_DOWN" in n for n in self.names(c)), c.items)

    def test_telemetry_gap_blocks(self):
        c = self.build(lt_gap=True)
        self.assertTrue(any("telemetrisi kesintisiz" in n for n in self.names(c)), c.items)

    def test_baseline_offset_and_watcher_ignores_old(self):
        c = self.build(old_bad=True)
        b = V.cmd_baseline(self.exp, self.er, self.raw, wall=lambda: 1_000_000.0)
        self.assertEqual(b["events_offset_bytes"], os.path.getsize(self.files["ev"]))
        self.assertEqual(b["events_line_count"], 5)
        before = open(self.files["ev"], "rb").read()
        w = V.Watcher(self.exp, self.er, self.raw, wall=lambda: 1_000_000.0)
        self.assertIsNone(w.poll())                      # eski LINK_DOWN karantina yapmaz
        self.assertEqual(before, open(self.files["ev"], "rb").read())
        open(self.files["ev"], "a").write(json.dumps({"event": "SWITCH_REMOVED", "t_epoch": 1_000_001.0}) + "\n")
        self.assertIsNotNone(w.poll())                   # baseline sonrası olay değerlendirilir

    def test_missing_tool_is_not_faked_pass(self):
        c = self.build(missing=("nc",))
        fails = self.names(c)
        self.assertTrue(any("A1 araçları" in n for n in fails) and any("A2 araçları" in n for n in fails), fails)

    def test_ping_loss_fails(self):
        c = self.build(loss="25")
        self.assertTrue(any("ping" in n for n in self.names(c)))

    def test_wrong_controller_experiment_id_fails(self):
        c = self.build(env_id="v5_fail_load_t2_BASKA")
        self.assertTrue(any("Controller ortamı" in n for n in self.names(c)))

    def test_switch_down_fails(self):
        c = self.build(mut=[lambda st: st["switches"].pop()])
        self.assertTrue(any("4 switch" in n for n in self.names(c)))


class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.er = os.path.join(self.d, "mr"); self.raw = os.path.join(self.er, "_raw"); os.makedirs(self.raw)
        self.exp = V.cmd_new(os.path.join(self.d, "s"), os.path.join(self.d, "e"), self.er, stamp="20261208T120000Z")
        self.ev = os.path.join(self.raw, self.exp + ".events.jsonl")
        self.w = V.Watcher(self.exp, self.er, self.raw, wall=lambda: T0 + 100)

    def put(self, *evs):
        with open(self.ev, "a") as f:
            for e in evs:
                e.update({"experiment_id": self.exp})
                f.write(json.dumps(e) + "\n")

    @staticmethod
    def link(name, a, b, t):
        return {"event": name, "t_epoch": t, "src_dpid": full(a[0]), "src_port": a[1], "dst_dpid": full(b[0]), "dst_port": b[1]}

    def test_expected_cut_is_not_quarantined(self):
        ER.cmd_mark(self.exp, "suspend_before", root=self.er)
        t = datetime.datetime.now().timestamp() + 5
        self.put(self.link("LINK_DOWN", ("8f46", 17), ("3841", 4), t), {"event": "TOPOLOGY_SNAPSHOT", "t_epoch": t, "detail": {"reason": "link_removed", "link_count": 3}})
        self.assertIsNone(self.w.poll())
        self.assertFalse(self.w.quarantined())

    def test_other_link_down_quarantines(self):
        self.put(self.link("LINK_DOWN", ("c544", 7), ("3841", 6), T0))
        self.assertIn("beklenmeyen", self.w.poll())
        self.assertTrue(self.w.quarantined())
        self.assertIn("AUTO_QUARANTINE", open(os.path.join(self.er, self.exp, "marks.jsonl")).read())

    def test_cut_link_before_suspend_quarantines(self):
        self.put(self.link("LINK_DOWN", ("8f46", 17), ("3841", 4), T0))
        self.assertIn("ÖNCE", self.w.poll())

    def test_topology_zero_quarantines(self):
        self.put({"event": "TOPOLOGY_SNAPSHOT", "t_epoch": T0, "detail": {"reason": "link_removed", "link_count": 0}})
        self.assertIn("bağlantıya düştü", self.w.poll())

    def test_partial_line_is_not_consumed(self):
        with open(self.ev, "a") as f:
            f.write('{"event": "SWITCH_REM')
        self.assertIsNone(self.w.poll())
        with open(self.ev, "a") as f:
            f.write('OVED", "t_epoch": 1}\n')
        self.assertIn("switch", self.w.poll())

    def test_lldp_silence_quarantines(self):
        lt = os.path.join(self.raw, self.exp + ".link_telemetry.jsonl")
        rows = []
        for a, b in (("ae4b:6", "8f46:4"), ("ae4b:7", "c544:6")):
            (da, pa), (db, pb) = a.split(":"), b.split(":")
            rows.append({"link_id": "%s:%s<->%s:%s" % (full(da).rjust(16, "0"), pa, full(db).rjust(16, "0"), pb), "t_epoch": T0 + 99,
                         "lldp_age_s": {"a_to_b": 12.0, "b_to_a": 14.0}})
        open(lt, "w").write("\n".join(json.dumps(r) for r in rows) + "\n")
        self.assertIn("LLDP", self.w.poll() or "")


class Terminal2Tests(unittest.TestCase):
    def test_marks_written_in_order_with_prompts(self):
        d = tempfile.mkdtemp(); er = os.path.join(d, "mr")
        exp = V.cmd_new(os.path.join(d, "s"), os.path.join(d, "e"), er, stamp="20261208T120000Z")
        ER.cmd_mark(exp, "ping_start", root=er)
        clk = [datetime.datetime.now(datetime.timezone.utc)]
        sleeps = []

        def sleep(s):
            clk[0] += datetime.timedelta(seconds=s * 40)      # sanal saat hızlı akar
            sleeps.append(s)
        prompts = []
        V.run_terminal2(exp, er, inp=lambda p: prompts.append(p) or "", sleep=sleep, clock=lambda: clk[0], out=open(os.devnull, "w"))
        m = ER._read_jsonl(os.path.join(er, exp, "marks.jsonl"))
        ev = [x["event"] for x in m]
        self.assertEqual(ev, ["ping_start", "suspend_before", "suspend_after", "resume_before", "resume_after"])
        self.assertFalse(any(x["backfilled"] for x in m))
        ts = [x["t_utc"] for x in m]
        self.assertEqual(ts, sorted(ts))
        self.assertEqual(len(prompts), 4)
        self.assertTrue(sleeps)                                # ping≈30 ve 30 sn bekleme gerçekten beklendi


# ------------------------------------------------------------------ analiz için sentetik deney
def synth(tmp, rx_bytes=55_000_000, collapse=False, drop_marks=(), isl_unfrozen=False, ai=True, run=None, ping_summary=True, ping_n=270,
          skip_csv=None, no_events=False, no_rx=False, bad_csv=False):
    er = os.path.join(tmp, "mr"); raw = os.path.join(er, "_raw"); os.makedirs(raw)
    exp = V.cmd_new(os.path.join(tmp, "s"), os.path.join(tmp, "e"), er, stamp="20261208T120000Z")
    d = os.path.join(er, exp)
    mk = {"exp_start": 0, "ping_start": 2, "load_start": 12, "suspend_before": 32, "suspend_after": 33.4, "resume_before": 63.8,
          "resume_after": 65.2, "load_end": 232, "ping_end": 272, "exp_end": 273}
    with open(os.path.join(d, "marks.jsonl"), "w") as f:
        for i, (k, v) in enumerate(sorted(mk.items(), key=lambda x: x[1])):
            if k in drop_marks:
                continue
            f.write(json.dumps({"seq": i + 1, "event": k, "t_utc": iso(T0 + v), "backfilled": False, "note": None, "recorded_utc": iso(T0 + v)}) + "\n")
    # port CSV
    hdr = ["timestamp_utc", "experiment_id", "label", "dpid", "dpid_hex", "port_no", "port_name", "link_up", "admin_up", "isl_port", "rx_pps", "tx_pps",
           "rx_packets", "tx_bytes"]
    with open(os.path.join(raw, exp + "_port.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(hdr)
        t = T0 - 70
        while t < T0 + 340:
            if skip_csv and skip_csv[0] <= t - T0 < skip_csv[1]:         # toplama duraksaması simülasyonu (satır yok)
                t += 5
                continue
            for s, p in PORTS:
                cut = (s, p) in V.CUT
                frozen = 34 <= t - T0 <= 66 and not isl_unfrozen
                rxp = 0.0 if (cut and frozen) else (50.0 if cut else 0.4)
                txb = 0
                if (s, p) == V.HOST_PORT:
                    txb = int(max(0.0, min(t - T0 - 12, 220.0)) * 250000 * 1.05)
                w.writerow([iso(t + 0.3), exp, "UNKNOWN", int(full(s), 16), full(s), p, "eth", 1, 1, "", rxp, 1.0, int(t), txb])
            t += 5
    ev = [{"event": "JOURNAL_START", "t_epoch": T0 - 60, "detail": {}}, {"event": "TOPOLOGY_SNAPSHOT", "t_epoch": T0 - 59, "detail": {"reason": "start", "switch_count": 4, "link_count": 4}}]
    L = lambda n, t, a=("8f46", 17), b=("3841", 4): {"event": n, "t_epoch": T0 + t, "src_dpid": full(a[0]), "src_port": a[1], "dst_dpid": full(b[0]), "dst_port": b[1]}
    ev += [L("LINK_DOWN", 45), L("LINK_FAILURE", 45.01), L("PATH_ACTIVE", 45.02), L("LINK_UP", 68), L("FAILBACK_COMPLETE", 80)]
    ev += [{"event": "TOPOLOGY_SNAPSHOT", "t_epoch": T0 + 90, "detail": {"reason": "periodic", "switch_count": 4, "link_count": 4}},
           {"event": "TOPOLOGY_SNAPSHOT", "t_epoch": T0 + 200, "detail": {"reason": "periodic", "switch_count": 4, "link_count": 4}}]
    if collapse:
        ev += [L("LINK_DOWN", 150, ("c544", 7), ("3841", 6)), {"event": "TOPOLOGY_SNAPSHOT", "t_epoch": T0 + 151, "detail": {"reason": "link_removed", "switch_count": 4, "link_count": 0}}]
    ev.sort(key=lambda e: e["t_epoch"])
    with open(os.path.join(raw, exp + ".events.jsonl"), "w") as f:
        for i, e in enumerate([] if no_events else ev):
            e.update({"experiment_id": exp, "seq": i, "t_utc": iso(e["t_epoch"])})
            f.write(json.dumps(e) + "\n")
    with open(os.path.join(raw, exp + ".link_telemetry.jsonl"), "w") as f:
        f.write(json.dumps({"experiment_id": exp, "t_epoch": T0 + 10, "link_id": "x", "lldp_age_s": {"a_to_b": 1.0, "b_to_a": 1.0}}) + "\n")
    tmpf = os.path.join(tmp, "tmpfiles"); os.makedirs(tmpf)
    with open(os.path.join(tmpf, exp + "_ping.txt"), "w") as f:
        for s in range(ping_n):
            if not (10 <= s < 22):
                f.write("64 bytes from 10.0.0.102: seq=%d ttl=64 time=5.2 ms\n" % s)
        if ping_summary:
            f.write("--- 10.0.0.102 ping statistics ---\n270 packets transmitted, 258 packets received, 4% packet loss\n")
    if not no_rx:
        open(os.path.join(tmpf, exp + "_received_bytes.txt"), "w").write("%d\n" % rx_bytes)
    for sn in ("before", "after"):
        open(os.path.join(tmpf, "%s_state_%s.json" % (exp, sn)), "w").write("{}")
    if bad_csv:                                          # ham CSV var ama zaman sütunu yok -> dilim üretilemez
        with open(os.path.join(raw, exp + "_port.csv"), "w") as f:
            f.write("a,b,c\n1,2,3\n")
    rsd = {"experiment_id": exp, "state": "completed", "ping_rc": 0, "client_rc": 0, "server_rc": 0, "rx_read_rc": 0}
    rsd.update(run or {})
    if rsd.get("state") is not None:
        json.dump({k: v for k, v in rsd.items() if v != "DEL"}, open(os.path.join(d, "run_state.json"), "w"))
    open(os.path.join(tmpf, exp + "_traffic.txt"), "w").write("Terminated\n")
    aip = os.path.join(tmp, "ai.jsonl")
    if ai:
        with open(aip, "w") as f:
            t = T0 - 60
            while t < T0 + 280:
                inside = T0 + 36.4 <= t and t + 5 <= T0 + 60.8
                pr = {"FAILURE": 0.95, "LOAD": 0.03, "NORMAL": 0.01, "CONGESTION": 0.01} if inside else {"LOAD": 0.95, "FAILURE": 0.02, "NORMAL": 0.02, "CONGESTION": 0.01}
                f.write(json.dumps({"window_start_utc": iso(t), "status": "ok", "predicted_label": max(pr, key=pr.get), "probabilities": pr,
                                    "emission_delay_s": 0.3, "rule_confirmed_failure": False}) + "\n")
                t += 5
    return exp, er, raw, tmpf, aip


class AnalyzeTests(unittest.TestCase):
    def run_one(self, **kw):
        tmp = tempfile.mkdtemp()
        exp, er, raw, tmpf, aip = synth(tmp, **{k: v for k, v in kw.items() if k in (
            "rx_bytes", "collapse", "drop_marks", "isl_unfrozen", "ai", "run", "ping_summary", "ping_n", "skip_csv", "no_events", "no_rx", "bad_csv")})
        pre = kw.get("pre")
        if pre:
            pre(er, exp)
        self.flog = V.finalize_record(exp, er, raw, tmp=tmpf)
        self.last = (er, raw, tmpf, aip, tmp, exp)
        cand = os.path.join(tmp, "cand")
        if kw.get("expect_refusal"):
            return None, cand, exp, tmp
        return V.analyze(exp, er, raw, cand, aip, wall=lambda: T0), cand, exp, tmp

    def failed(self, s):
        return [(i["check"], i["detail"]) for i in s["checks"] if i["status"] == "FAIL"]

    def test_clean_experiment_is_candidate_and_annotation_valid(self):
        s, cand, exp, tmp = self.run_one()
        self.assertEqual(s["verdict"], "CANDIDATE", self.failed(s))
        self.assertGreaterEqual(s["reliable_failure_windows"], 3)
        ann = os.path.join(cand, exp, "annotations_v5_fail_load_t2.csv")
        rows = list(csv.DictReader(open(ann)))
        self.assertEqual(rows[0]["label"], "FAILURE")
        DL = V.DL
        a = DL.validate_annotation(rows[0])
        # etiket aralığı operatör Suspend/Resume işaretleri içinde (±3 sn pay)
        self.assertGreaterEqual(a["start"].timestamp(), T0 + 33.4 + 3 - 5)
        self.assertLessEqual(a["end"].timestamp(), T0 + 63.8 - 3 + 5)
        cb = s["catboost"]
        self.assertTrue(cb["recognized_as_failure"])
        self.assertEqual(cb["false_failure_label_outside"], 0)
        # mevcut aday/579 gözlemli dosyalara dokunulmadı: yalnızca verilen aday kökü yazıldı
        self.assertFalse(s["existing_dataset_modified"])

    def test_ten_fold_byte_discrepancy_is_detected(self):
        s, _, _, _ = self.run_one(rx_bytes=5_500_000)      # 2.507.500 / 25.075.000 benzeri 10× tutarsızlık
        self.assertEqual(s["verdict"], "QUARANTINE")
        self.assertTrue(any("tutarlı" in c for c, _ in self.failed(s)), self.failed(s))

    def test_topology_collapse_quarantines_and_no_annotations(self):
        s, cand, exp, _ = self.run_one(collapse=True)
        self.assertEqual(s["verdict"], "QUARANTINE")
        self.assertFalse(os.path.exists(os.path.join(cand, exp, "annotations_v5_fail_load_t2.csv")))
        rows = list(csv.DictReader(open(os.path.join(cand, exp, "windows.csv"))))
        self.assertTrue(all(r["decision"] == "UNKNOWN" for r in rows))

    def test_missing_resume_marks_quarantine(self):
        _, cand, exp, _ = self.run_one(drop_marks=("resume_before", "resume_after"), expect_refusal=True)
        self.assertFalse(V.finalize_ok(self.flog))                       # eksik işaretle finalize EDİLMEZ
        self.assertTrue(any("eksik işaretler" in d for _, _, d in self.flog), self.flog)
        er, raw, tmpf, aip, tmp, exp = self.last
        with self.assertRaises(RuntimeError):
            V.analyze(exp, er, raw, cand, aip, wall=lambda: T0)
        self.assertFalse(os.path.exists(os.path.join(cand, exp)))

    def test_isl_not_frozen_windows_stay_unknown(self):
        s, _, _, _ = self.run_one(isl_unfrozen=True)
        self.assertEqual(s["reliable_failure_windows"], 0)
        self.assertEqual(s["verdict"], "QUARANTINE")

    def test_auto_quarantine_file_blocks_candidate(self):
        def pre(er, exp):
            json.dump({"reason": "test"}, open(os.path.join(er, exp, "QUARANTINE.json"), "w"))
        s, cand, exp, _ = self.run_one(pre=pre)
        self.assertEqual(s["verdict"], "QUARANTINE")
        self.assertFalse(os.path.exists(os.path.join(cand, exp, "annotations_v5_fail_load_t2.csv")))

    def test_backfilled_marks_rejected(self):
        def pre(er, exp):
            p = os.path.join(er, exp, "marks.jsonl")
            rows = [json.loads(l) for l in open(p)]
            for r in rows:
                if r["event"] == "suspend_after":
                    r["backfilled"] = True
            open(p, "w").write("\n".join(json.dumps(r) for r in rows) + "\n")
        s, _, _, _ = self.run_one(pre=pre)
        self.assertTrue(any("backfilled" in c for c, _ in self.failed(s)))


def tree(d):
    out = {}
    for r, _, fs in os.walk(d):
        for f in fs:
            p = os.path.join(r, f)
            out[p] = open(p, "rb").read()
    return out


class InfrastructureTests(unittest.TestCase):
    """Gerçek deneyde yaşanan kayıt hatalarının çevrimdışı yeniden üretimi (GNS3/Docker/Controller yok)."""
    run_one = AnalyzeTests.run_one
    failed = AnalyzeTests.failed

    def refused(self, **kw):
        _, cand, exp, tmp = self.run_one(expect_refusal=True, **kw)
        return cand, exp

    def test_early_finalize_while_experiment_running_writes_nothing(self):
        # 05_sonuc.sh deney sürerken: durum=running, ping dosyası yarım (özet satırı yok), rx dosyası yok, exp_end/ping_end işareti yok
        tmp = tempfile.mkdtemp()
        exp, er, raw, tmpf, aip = synth(tmp, run={"state": "running", "ping_rc": "DEL", "client_rc": "DEL", "server_rc": "DEL"},
                                        ping_summary=False, ping_n=96, no_rx=True, drop_marks=("ping_end", "exp_end", "load_end"))
        d = os.path.join(er, exp)
        before = tree(d)
        log = V.finalize_record(exp, er, raw, tmp=tmpf)
        self.assertFalse(V.finalize_ok(log))
        txt = " | ".join(x[2] for x in log)
        for needle in ("completed", "eksik işaretler", "özet satırı yok", "alıcı bayt"):
            self.assertIn(needle, txt)
        self.assertEqual(before, tree(d))                                  # tek bayt yazılmadı (manifest/ping.jsonl/traffic yok)
        self.assertFalse(os.path.exists(os.path.join(d, "manifest.json")))
        with self.assertRaises(RuntimeError):
            V.analyze(exp, er, raw, os.path.join(tmp, "cand"), aip, wall=lambda: T0)
        self.assertFalse(os.path.exists(os.path.join(tmp, "cand")))        # aday dizini bile açılmadı

    def test_aborted_experiment_is_never_finalized(self):
        cand, exp = self.refused(run={"state": "aborted"})
        self.assertTrue(any("aborted" in d for _, _, d in self.flog))
        self.assertFalse(os.path.exists(os.path.join(self.last[0], exp, "manifest.json")))

    def test_tcp_receiver_failure_blocks(self):
        self.refused(no_rx=True)                                          # alıcı dosyası yok
        self.assertTrue(any("alıcı bayt" in d for _, _, d in self.flog))
        s, *_ = self.run_one(run={"server_rc": 1})                          # alıcı sıfır dışı çıktı
        self.assertEqual(s["verdict"], "QUARANTINE")
        self.assertTrue(any("alıcı" in c for c, _ in self.failed(s)))
        s, *_ = self.run_one(rx_bytes=0)                                    # 0 bayt alındı
        self.assertEqual(s["verdict"], "QUARANTINE")

    def test_missing_exit_codes_block(self):
        self.refused(run={"ping_rc": "DEL"})
        self.assertTrue(any("ping_rc" in d for _, _, d in self.flog))

    def test_ping_nonzero_exit_is_quarantine(self):
        s, *_ = self.run_one(run={"ping_rc": 1})
        self.assertEqual(s["verdict"], "QUARANTINE")
        self.assertTrue(any("ping süreci çıkış" in c for c, _ in self.failed(s)))

    def test_short_ping_with_summary_is_quarantine(self):
        tmp = tempfile.mkdtemp()
        exp, er, raw, tmpf, aip = synth(tmp)
        open(os.path.join(tmpf, exp + "_ping.txt"), "w").write(
            "".join("64 bytes from 10.0.0.102: seq=%d ttl=64 time=5.2 ms\n" % i for i in range(96)) +
            "--- 10.0.0.102 ping statistics ---\n96 packets transmitted, 84 packets received, 12% packet loss\n")
        self.assertTrue(V.finalize_ok(V.finalize_record(exp, er, raw, tmp=tmpf)))
        s = V.analyze(exp, er, raw, os.path.join(tmp, "cand"), aip, wall=lambda: T0)
        self.assertEqual(s["verdict"], "QUARANTINE")
        self.assertTrue(any("gönderilen = 270" in c for c, _ in self.failed(s)), self.failed(s))

    def test_events_file_missing_or_empty_blocks_finalize(self):
        self.refused(no_events=True)
        self.assertTrue(any("ham dosya yok/boş" in d and "events" in d for _, _, d in self.flog), self.flog)
        tmp = tempfile.mkdtemp()
        exp, er, raw, tmpf, aip = synth(tmp)
        os.remove(os.path.join(raw, exp + ".events.jsonl"))
        self.assertFalse(V.finalize_ok(V.finalize_record(exp, er, raw, tmp=tmpf)))
        self.assertFalse(os.path.exists(os.path.join(er, exp, "manifest.json")))

    def test_port_csv_present_but_slice_fails_marks_finalize_failed(self):
        self.run_one(bad_csv=True, expect_refusal=True)
        er, raw, tmpf, aip, tmp, exp = self.last
        self.assertFalse(V.finalize_ok(self.flog))
        self.assertEqual(V.read_run(os.path.join(er, exp))["state"], "finalize_failed")
        self.assertFalse(os.path.exists(os.path.join(er, exp, "manifest.json")))     # sahte 'tamam' manifesti YOK
        with self.assertRaises(RuntimeError):
            V.analyze(exp, er, raw, os.path.join(tmp, "cand"), aip, wall=lambda: T0)
        self.assertTrue(any(st == "HATA" for _, st, _ in self.flog), self.flog)

    def test_second_finalize_is_idempotent_and_rerun_blocked_for_failed(self):
        tmp = tempfile.mkdtemp()
        exp, er, raw, tmpf, aip = synth(tmp)
        self.assertTrue(V.finalize_ok(V.finalize_record(exp, er, raw, tmp=tmpf)))
        d = os.path.join(er, exp); before = tree(d)
        log = V.finalize_record(exp, er, raw, tmp=tmpf)
        self.assertEqual(log[0][1], "zaten yapılmış")
        self.assertEqual(before, tree(d))

    def test_same_experiment_cannot_be_started_twice(self):
        tmp = tempfile.mkdtemp()
        exp, er, raw, tmpf, aip = synth(tmp, run={"state": None})        # run_state yok: yeni kimlik
        os.remove(os.path.join(er, exp, "marks.jsonl"))
        open(os.path.join(raw, exp + ".events.jsonl"), "a").write("")
        b = V.cmd_baseline(exp, er, raw)
        self.assertEqual(V.read_run(os.path.join(er, exp))["state"], "claimed")
        with self.assertRaises(SystemExit):
            V.cmd_baseline(exp, er, raw)                                   # ikinci talep reddedilir
        V.cmd_run_state(exp, "running", er)
        with self.assertRaises(SystemExit):
            V.cmd_run_state(exp, "running", er)                            # running -> running yok
        V.cmd_run_state(exp, "aborted", er)
        with self.assertRaises(SystemExit):
            V.cmd_run_state(exp, "completed", er)                          # aborted -> completed yok

    def test_preflight_rejects_used_identity(self):
        t = PreflightTests("test_all_good")
        for fn in ("run_state.json", "baseline.json", "manifest.json", "QUARANTINE.json"):
            c = t.build(used_file=fn)
            self.assertTrue(any("ilk kez kullanılıyor" in n for n in t.names(c)), (fn, t.names(c)))
        self.assertEqual(t.names(t.build()), [])

    def test_new_session_refused_while_previous_open(self):
        tmp = tempfile.mkdtemp()
        er = os.path.join(tmp, "mr"); os.makedirs(er)
        sf, ef = os.path.join(tmp, "s"), os.path.join(tmp, "e")
        old = V.cmd_new(sf, ef, er, stamp="20261208T120000Z")
        V.cmd_new(sf, ef, er, force_new=True, stamp="20261208T130000Z")        # hiç başlatılmamış: değiştirilebilir
        old = open(sf).read().strip()
        json.dump({"state": "running"}, open(os.path.join(er, old, "run_state.json"), "w"))
        with self.assertRaises(SystemExit):
            V.cmd_new(sf, ef, er, force_new=True, stamp="20261208T140000Z")    # çalışan/yarım deney üzerine yeni kimlik YOK
        json.dump({"reason": "x"}, open(os.path.join(er, old, "QUARANTINE.json"), "w"))
        V.cmd_new(sf, ef, er, force_new=True, stamp="20261208T150000Z")        # karantinayla kapatılınca serbest

    def test_stall_in_critical_interval_quarantines_noncritical_warns(self):
        s, *_ = self.run_one(skip_csv=(255, 260))                              # 'gerçek' deneydeki gibi: sonda 10+ sn boşluk
        self.assertEqual(s["verdict"], "CANDIDATE", self.failed(s))
        self.assertTrue(any(i["status"] == "WARN" and "duraksaması (VM/süreç) raporu" in i["check"] for i in s["checks"]))
        s, *_ = self.run_one(skip_csv=(45, 50))                                # Suspend/Resume sırasında duraksama
        self.assertEqual(s["verdict"], "QUARANTINE")
        self.assertTrue(any("kritik aralıkta" in c for c, _ in self.failed(s)), self.failed(s))

    def test_controller_path_mismatch_and_agent_log_mismatch_fail(self):
        t = PreflightTests("test_all_good")
        c = t.build(env_extra={"SDN_EVENT_LOG_PATH": "/tmp/yanlis.events.jsonl"})
        self.assertTrue(any("SDN_EVENT_LOG_PATH" in n for n in t.names(c)))
        c = t.build(agent_log="/tmp/baska_ai.jsonl")
        self.assertTrue(any("CatBoost Agent" in n for n in t.names(c)))

    def test_events_file_stale_or_missing_fails_preflight(self):
        t = PreflightTests("test_all_good")
        c = t.build()
        os.remove(t.files["ev"])
        # build() ile dosya yeniden yazıldığından, silinmiş dosya senaryosu doğrudan preflight ile
        proc, er, raw, sp = t.proc, t.er, t.raw, t.sp
        c2 = V.preflight(t.exp, er, raw, sp, proc, lambda cmd, timeout=15: (0, ""), lambda s: None, lambda: 1_000_000.0, ai_log=t.files["ai"], environ={})
        self.assertTrue(any("olay günlüğü var ve yazılabilir" in n for n in t.names(c2)))


if __name__ == "__main__":
    unittest.main()
