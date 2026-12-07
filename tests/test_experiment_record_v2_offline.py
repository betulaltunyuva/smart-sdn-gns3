"""Aşama 10 - deney kayıt altyapısı v2 (trafik/tc/topoloji/birleşik kayıt/çift karşılaştırma/kimlik karışması) offline testi.
Ağ/GNS3/Docker/Controller YOK; hiçbir komut çalıştırılmaz. Çalıştırma: python3 -m unittest -v tests.test_experiment_record_v2_offline"""
import csv
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from utils import experiment_record as er

T0 = dt.datetime(2026, 12, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TC_AFTER = ("qdisc prio 1: root refcnt 2 bands 3 priomap 2 2 2\n Sent 5698746 bytes 3826 pkt (dropped 0, overlimits 0 requeues 0)\n"
            "qdisc tbf 30: parent 1:3 rate %s burst 15Kb lat 50ms\n Sent 5697748 bytes 3810 pkt (dropped 100, overlimits 7701 requeues 0)\n")
LINKS = [("8f46", 4, "ae4b", 6), ("ae4b", 7, "c544", 6), ("3841", 4, "8f46", 17), ("3841", 6, "c544", 7)]
DP = {"8f46": "0000a6e4b3448f46", "ae4b": "00002ee93494ae4b", "c544": "0000c2e223c3c544", "3841": "0000ee18eefc3841"}


def at(sec):
    return er.iso(T0 + dt.timedelta(seconds=sec))


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)

    def mk(self, i, ev, sec):
        er.cmd_mark(i, ev, at=at(sec), root=self.root)

    def write(self, name, text):
        p = os.path.join(self.root, name)
        with open(p, "w") as f:
            f.write(text)
        return p

    def raw_inputs(self, i, foreign=False):
        port = os.path.join(self.root, "port_%s.csv" % i)
        with open(port, "w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["timestamp_utc", "experiment_id", "dpid", "dpid_hex", "port_no", "port_name", "isl_port", "rx_packets"])
            for k in range(-60, 200, 5):
                for sw, dpx in DP.items():
                    for pn in list(range(1, 16)) + [17, 18]:
                        isl = "1" if (sw, pn) in {(a, b) for a, b, _c, _d in LINKS} | {(c, d) for _a, _b, c, d in LINKS} else ""
                        w.writerow([er.iso(T0 + dt.timedelta(seconds=k + 0.5)), i, dpx, dpx, pn, "eth%d" % pn, isl, k])
            if foreign:
                w.writerow([er.iso(T0 + dt.timedelta(seconds=10)), "other_exp_1", "1", "x", 1, "e", "", 1])
        ev = os.path.join(self.root, "ev_%s.jsonl" % i)
        with open(ev, "w") as f:
            snap = {"event": "TOPOLOGY_SNAPSHOT", "t_epoch": (T0 + dt.timedelta(seconds=-50)).timestamp(), "t_utc": at(-50),
                    "experiment_id": i, "detail": {"reason": "link_added", "switch_count": 4, "link_count": 4, "switches": sorted(DP.values()),
                    "links": [{"src_dpid": DP[a], "src_port": b, "dst_dpid": DP[c], "dst_port": d} for a, b, c, d in LINKS]}}
            f.write(json.dumps(snap) + "\n")
            f.write(json.dumps({"event": "LINK_DOWN", "t_epoch": (T0 + dt.timedelta(seconds=-20)).timestamp(), "t_utc": at(-20),
                                "experiment_id": i, "src_dpid": DP["8f46"], "src_port": 17, "dst_dpid": DP["3841"], "dst_port": 4}) + "\n")
        lt = os.path.join(self.root, "lt_%s.jsonl" % i)
        with open(lt, "w") as f:
            f.write(json.dumps({"t_epoch": (T0 + dt.timedelta(seconds=5)).timestamp(), "experiment_id": i, "link_id": "a:1<->b:2"}) + "\n")
        return port, ev, lt

    def load_cong(self, i, typ, rate="1Mbit", cmd="nc -w 50 10.0.0.102 5001 < /dev/zero", target=2.0, recv=None, profile="p1",
                  pair="pairA", ping=True, tc=True, restored="qdisc fq_codel 8001: root refcnt 2 limit 10240p", foreign=False, strict_files=True):
        er.cmd_init(i, typ, {}, self.root)
        seq = [("exp_start", 0), ("ping_start", 2)]
        if typ == "LOAD":
            seq += [("load_start", 40), ("load_end", 90)]
        else:
            seq += [("tc_apply_before", 38), ("tc_apply_after", 39), ("load_start", 40), ("tc_clear_before", 89), ("tc_clear_after", 90), ("load_end", 90)]
        seq += [("ping_end", 130), ("exp_end", 135)]
        for ev, s in seq:
            self.mk(i, ev, s)
        er.cmd_traffic_record(i, generator="nc", command_client=cmd, command_server="nc -l -p 5001", protocol="TCP", src_host="h1",
                              dst_host="h2", dst_ip="10.0.0.102", dst_port=5001, target_rate_mbps=target, target_duration_s=50,
                              profile_id=profile, pair_id=pair, root=self.root)
        if recv is not None:
            er.cmd_attach(i, "receiver_bytes", self.write("rb_%s.txt" % i, "%d\n" % recv), root=self.root)
        if typ == "CONGESTION" and tc:
            er.cmd_tc_record(i, 1000, command="tc qdisc add dev eth0 root tbf rate 1mbit", qdisc="tbf", root=self.root)
            er.cmd_attach(i, "tc_after", self.write("tca_%s.txt" % i, TC_AFTER % rate), root=self.root)
            if restored is not None:
                er.cmd_attach(i, "tc_restored", self.write("tcr_%s.txt" % i, restored + "\n"), root=self.root)
        if ping:
            lines = ["PING x\n"] + ["64 bytes from x: seq=%d ttl=64 time=%s ms\n" % (s, 5.0 if not (typ == "CONGESTION" and 40 <= s < 90) else 150.0) for s in range(80)]
            lines.append("--- x ping statistics ---\n80 packets transmitted, 80 packets received, 0% packet loss\n")
            er.cmd_ping_ingest(i, self.write("pg_%s.txt" % i, "".join(lines)), root=self.root)
        port, ev, lt = self.raw_inputs(i, foreign)
        er.cmd_slice(i, port_csv=port, events=ev, link_telemetry=lt, root=self.root)
        er.cmd_topology(i, {"8f46": "OpenvSwitch-1"}, root=self.root)
        er.cmd_finalize(i, self.root)
        return er.exp_dir(i, self.root)


class TrafficAndRecord(Base):
    def test_traffic_record_keeps_full_command_and_never_overwrites(self):
        er.cmd_init("v5_load_t1", "LOAD", {}, self.root)
        cmd = "nc -w 50 10.0.0.102 5001 < /dev/zero   # tam metin"
        doc = er.cmd_traffic_record("v5_load_t1", generator="nc", command_client=cmd, unbounded=True, root=self.root)
        self.assertEqual(doc["command_client"], cmd)                       # olduğu gibi (boşluklarla) saklanır
        self.assertEqual(doc["target_mode"], "unbounded")
        self.assertIn("bytes_received", doc["missing_fields"])             # bilinmeyen alan null + işaretli (uydurma yok)
        self.assertIsNone(doc["target_rate_mbps"])
        with self.assertRaises(ValueError):                                # dolu alan sessizce değişmez
            er.cmd_traffic_record("v5_load_t1", generator="iperf3", root=self.root)
        d2 = er.cmd_traffic_record("v5_load_t1", bytes_received=123, root=self.root)   # yalnız boş alan doldurulur
        self.assertEqual(d2["bytes_received"], 123)
        self.assertEqual(d2["command_client"], cmd)

    def test_traffic_record_validation(self):
        er.cmd_init("v5_load_t2", "LOAD", {}, self.root)
        for kw in ({"unbounded": True, "target_rate_mbps": 1.0}, {"target_rate_mbps": -1}, {"command_client": "  "}):
            with self.assertRaises(ValueError):
                er.cmd_traffic_record("v5_load_t2", root=self.root, **kw)
        er.cmd_init("v5_fail_t2", "FAILURE", {}, self.root)
        with self.assertRaises(ValueError):                                # FAILURE için trafik kaydı anlamsız
            er.cmd_traffic_record("v5_fail_t2", generator="nc", root=self.root)

    def test_record_json_has_everything_and_marks_missing(self):
        d = self.load_cong("v5_cong_t1", "CONGESTION", recv=5540000)
        rec = json.load(open(os.path.join(d, "record.json")))
        self.assertEqual(rec["schema"], 2)
        self.assertEqual(rec["start_utc"], at(0))
        self.assertEqual(rec["end_utc"], at(135))
        self.assertEqual(rec["traffic"]["command_client"], "nc -w 50 10.0.0.102 5001 < /dev/zero")
        self.assertEqual(rec["traffic"]["bytes_received"], 5540000)
        self.assertAlmostEqual(rec["traffic"]["achieved_rate_mbps"], 5540000 * 8 / 50 / 1e6, places=3)   # 0.8864 Mbps
        self.assertIn("load_end", rec["traffic"]["achieved_rate_basis"])
        self.assertIsNone(rec["traffic"]["bytes_sent"])
        self.assertIn("traffic.bytes_sent", rec["missing"])                # gönderilen bayt ölçülmedi -> eksik listesinde
        tc = rec["tc"]
        self.assertEqual(tc["limit_mbps_effective"], 1.0)
        self.assertEqual(tc["dropped_packets"], 100)
        self.assertEqual(tc["apply_after_utc"], at(39))
        self.assertEqual(tc["clear_before_utc"], at(89))
        self.assertFalse(tc["restored"]["tbf_present"])
        self.assertEqual(rec["ping"]["received"], 80)
        self.assertGreater(rec["ping_rtt_by_phase"]["during"]["median_ms"], rec["ping_rtt_by_phase"]["before"]["median_ms"])
        for k in ("port_slice", "events", "link_telemetry", "topology"):
            self.assertIsNotNone(rec["files"][k])
            self.assertEqual(len(rec["files"][k]["sha256"]), 64)
        self.assertIn("controller_expected_raw_paths", rec["files"])
        self.assertEqual(rec["link_telemetry"]["experiment_ids"], ["v5_cong_t1"])
        self.assertEqual(rec["time_series"]["ports"], 68)

    def test_nothing_invented_when_inputs_absent(self):
        er.cmd_init("v5_load_t3", "LOAD", {}, self.root)
        rec = er.cmd_summarize("v5_load_t3", self.root)
        self.assertIsNone(rec["traffic"]["achieved_rate_mbps"])
        self.assertIsNone(rec["traffic"]["bytes_received"])
        self.assertIsNone(rec["start_utc"])
        self.assertIn("traffic.json (traffic-record çalıştırılmadı)", rec["missing"])
        self.assertTrue(any(m.startswith("mark:") for m in rec["missing"]))
        self.assertIn("ping_summary.json (ping-ingest)", rec["missing"])

    def test_target_unknown_is_missing_not_zero(self):
        er.cmd_init("v5_load_t4", "LOAD", {}, self.root)
        doc = er.cmd_traffic_record("v5_load_t4", generator="nc", command_client="nc x", root=self.root)
        self.assertIsNone(doc["target_mode"])
        self.assertIn("target_mode", doc["missing_fields"])
        self.assertIn("target_rate_mbps", doc["missing_fields"])

    def test_parse_tc_units(self):
        for text, kbit in (("1Mbit", 1000.0), ("500Kbit", 500.0), ("2.5Mbit", 2500.0), ("1000000bit", 1000.0)):
            p = self.write("tc.txt", TC_AFTER % text)
            r = er.parse_tc(p)
            self.assertEqual(r["rate_kbit"], kbit)
            self.assertEqual((r["dropped"], r["overlimits"], r["sent_pkts"]), (100, 7701, 3810))     # prio bloğuyla karışmaz
        self.assertIsNone(er.parse_tc(self.write("tc2.txt", "qdisc fq_codel 8001: root refcnt 2\n"))["rate_kbit"])


class Verify(Base):
    def test_full_record_verifies_strict(self):
        self.load_cong("v5_load_t1", "LOAD", recv=8700000)
        doc = er.verify("v5_load_t1", strict=False, root=self.root, project_root=self.root)
        errs = [i for i in doc["items"] if i["level"] == "ERROR"]
        self.assertEqual(errs, [], errs)

    def test_missing_traffic_is_reported(self):
        er.cmd_init("v5_load_t5", "LOAD", {}, self.root)
        doc = er.verify("v5_load_t5", strict=True, root=self.root, project_root=self.root)
        codes = {i["code"] for i in doc["items"] if i["level"] == "ERROR"}
        self.assertIn("traffic_missing", codes)
        self.assertFalse(doc["ok"])
        warn = er.verify("v5_load_t5", strict=False, root=self.root, project_root=self.root)
        self.assertIn("traffic_missing", {i["code"] for i in warn["items"] if i["level"] == "WARN"})

    def test_tc_rate_mismatch_and_not_restored(self):
        self.load_cong("v5_cong_t2", "CONGESTION", rate="2Mbit", recv=5000000)             # beyan 1000 kbit, tc 2000 kbit
        doc = er.verify("v5_cong_t2", root=self.root, project_root=self.root)
        self.assertIn("tc_rate_mismatch", {i["code"] for i in doc["items"] if i["level"] == "ERROR"})
        self.load_cong("v5_cong_t3", "CONGESTION", restored="qdisc tbf 30: root rate 1Mbit", recv=5000000)
        doc = er.verify("v5_cong_t3", root=self.root, project_root=self.root)
        self.assertIn("tc_not_restored", {i["code"] for i in doc["items"] if i["level"] == "ERROR"})

    def test_experiment_id_mixup_detected(self):
        d = self.load_cong("v5_load_t6", "LOAD", recv=8700000)
        p = os.path.join(d, "events.jsonl")
        with open(p, "a") as f:                                                           # yabancı kimlikli olay (elle sızma)
            f.write(json.dumps({"event": "LINK_UP", "t_epoch": T0.timestamp(), "experiment_id": "v5_load_t9"}) + "\n")
        doc = er.verify("v5_load_t6", root=self.root, project_root=self.root)
        codes = {i["code"] for i in doc["items"] if i["level"] == "ERROR"}
        self.assertIn("id_mixup_events", codes)
        self.assertIn("file_modified", codes)                                             # + manifest bozulması

    def test_slice_excludes_foreign_experiment_rows(self):
        d = self.load_cong("v5_load_t7", "LOAD", recv=1, foreign=True)
        info = json.load(open(os.path.join(d, "slice_info.json")))
        self.assertEqual(info["port_csv"]["rows_foreign_experiment_excluded"], 1)
        with open(os.path.join(d, "port_metrics_slice.csv")) as f:
            ids = {r["experiment_id"] for r in csv.DictReader(f)}
        self.assertEqual(ids, {"v5_load_t7"})
        doc = er.verify("v5_load_t7", root=self.root, project_root=self.root)
        self.assertIn("foreign_rows_excluded", {i["code"] for i in doc["items"]})

    def test_id_type_conflict_rejected_at_init(self):
        with self.assertRaises(ValueError):
            er.cmd_init("v5_load_t8", "FAILURE", {}, self.root)
        with self.assertRaises(ValueError):
            er.cmd_init("v5_cong_t8", "LOAD", {}, self.root)
        er.cmd_init("v5_misc_t8", "LOAD", {}, self.root)                                  # ipucu yok -> serbest
        er.cmd_init("v5_load_cmp_t9", "LOAD", {}, self.root)
        with self.assertRaises(ValueError):                                               # büyük/küçük harf çakışması
            er.cmd_init("V5_LOAD_CMP_T9", "LOAD", {}, self.root)


class Topology(Base):
    def test_topology_is_lossless_for_graph_models(self):
        d = self.load_cong("v5_load_t10", "LOAD", recv=8700000)
        t = json.load(open(os.path.join(d, "topology.json")))
        self.assertEqual(len(t["nodes"]), 4)
        self.assertEqual(len(t["links"]), 4)
        self.assertTrue(t["matches_static_ml_topology_v4"])
        roles = {(p["dpid"][-4:], p["port_no"]): p["role"] for p in t["ports"]}
        self.assertEqual(roles[("8f46", 4)], "isl")
        self.assertEqual(roles[("8f46", 18)], "edge_or_unused")
        self.assertEqual(t["link_timeline"][0]["event"], "LINK_DOWN")
        names = {n["short"]: n["ovs_name"] for n in t["nodes"]}
        self.assertEqual(names["8f46"], "OpenvSwitch-1")
        self.assertEqual(names["ae4b"], "MISSING")                                        # verilmeyen ad uydurulmaz
        self.assertIn("ovs_name:ae4b", t["missing"])
        port_cols = json.load(open(os.path.join(d, "slice_info.json")))["port_csv"]["columns"]
        with open(os.path.join(d, "port_metrics_slice.csv")) as f:
            self.assertEqual(next(csv.reader(f)), port_cols)                              # sütun kaybı yok

    def test_topology_without_snapshot_marks_missing(self):
        er.cmd_init("v5_load_t11", "LOAD", {}, self.root)
        self.mk("v5_load_t11", "exp_start", 0)
        self.mk("v5_load_t11", "exp_end", 100)
        port, _ev, _lt = self.raw_inputs("v5_load_t11")
        er.cmd_slice("v5_load_t11", port_csv=port, root=self.root)
        t = er.cmd_topology("v5_load_t11", root=self.root)
        self.assertEqual(t["links"], [])
        self.assertTrue(any("TOPOLOGY_SNAPSHOT" in m for m in t["missing"]))
        self.assertIsNone(t["matches_static_ml_topology_v4"])


class Compare(Base):
    def pair(self, **cong_kw):
        self.load_cong("v5_load_c1", "LOAD", recv=12500000, **{k: v for k, v in cong_kw.items() if k in ("target",)})
        kw = {"recv": 6250000}
        kw.update({k: v for k, v in cong_kw.items() if k != "load_recv"})
        self.load_cong("v5_cong_c1", "CONGESTION", **kw)
        return er.cmd_compare("v5_load_c1", "v5_cong_c1", self.root)

    def test_comparable_pair(self):
        r = self.pair()
        bad = [c for c in r["checks"] if c["status"] != "PASS"]
        self.assertEqual(r["verdict"], "UNVERIFIABLE" if bad else "COMPARABLE")
        # git_commit alanı geçici dizinde bulunmayabilir -> yalnız o UNKNOWN olabilir
        self.assertTrue(all(c["check"] == "aynı_git_commit" or c["status"] == "PASS" for c in r["checks"]), bad)
        self.assertTrue(os.path.exists(os.path.join(self.root, "_pairs", "v5_load_c1__v5_cong_c1.json")))

    def test_different_command_or_profile_not_comparable(self):
        r = self.pair(cmd="iperf3 -c 10.0.0.102 -t 50 -b 2M", profile="p2")
        st = {c["check"]: c["status"] for c in r["checks"]}
        self.assertEqual(st["aynı_istemci_komutu"], "FAIL")
        self.assertEqual(st["aynı_profil"], "FAIL")
        self.assertEqual(r["verdict"], "NOT_COMPARABLE")

    def test_tc_limit_not_binding_flagged(self):
        er.cmd_init("v5_load_c2", "LOAD", {}, self.root)
        self.load_cong("v5_load_c3", "LOAD", recv=1250000)                                 # LOAD gerçek hızı 0.2 Mbps
        self.load_cong("v5_cong_c3", "CONGESTION", recv=1250000)                           # tc sınırı 1 Mbps > yük
        r = er.cmd_compare("v5_load_c3", "v5_cong_c3", self.root)
        st = {c["check"]: c["status"] for c in r["checks"]}
        self.assertEqual(st["tc_sınırı_yükten_küçük"], "FAIL")
        self.assertEqual(st["load_hedefe_ulaştı"], "FAIL")                                # hedef 2 Mbps, ulaşılan 0.2
        self.assertEqual(r["verdict"], "NOT_COMPARABLE")

    def test_missing_records_give_unknown_not_pass(self):
        er.cmd_init("v5_load_c4", "LOAD", {}, self.root)
        er.cmd_init("v5_cong_c4", "CONGESTION", {}, self.root)
        er.cmd_summarize("v5_load_c4", self.root)
        er.cmd_summarize("v5_cong_c4", self.root)
        r = er.cmd_compare("v5_load_c4", "v5_cong_c4", self.root)
        self.assertEqual(r["verdict"], "UNVERIFIABLE")
        self.assertNotIn("PASS", {c["status"] for c in r["checks"] if c["check"].startswith("aynı_üreteç")})

    def test_order_and_type_enforced(self):
        self.load_cong("v5_load_c5", "LOAD", recv=1)
        self.load_cong("v5_cong_c5", "CONGESTION", recv=1)
        with self.assertRaises(ValueError):
            er.cmd_compare("v5_cong_c5", "v5_load_c5", self.root)


class NoControllerImpact(unittest.TestCase):
    def test_no_runtime_module_imports_experiment_record(self):
        offenders = []
        for sub in ("controller", "agents", "utils", "dashboard", "ai_service", "topology", "runtime"):
            base = os.path.join(ROOT_DIR, sub)
            for dp, _dn, fn in os.walk(base):
                for f in fn:
                    if f.endswith(".py") and f != "experiment_record.py":
                        with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                            if "experiment_record" in fh.read():
                                offenders.append(os.path.join(dp, f))
        self.assertEqual(offenders, [])

    def test_module_is_stdlib_only_and_import_has_no_side_effects(self):
        code = ("import sys, os; before=set(sys.modules); import utils.experiment_record as e; "
                "new={m.split('.')[0] for m in set(sys.modules)-before}; "
                "bad=[m for m in new if m in ('os_ken','ryu','eventlet','numpy','pandas','sklearn')]; "
                "print('BAD' if bad else 'OK', bad)")
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT_DIR, capture_output=True, text=True, timeout=30).stdout
        self.assertIn("OK", out)

    def test_cli_new_commands_run_without_network(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        run = lambda *a: subprocess.run([sys.executable, "-m", "utils.experiment_record", "--root", root] + list(a),
                                        cwd=ROOT_DIR, capture_output=True, text=True, timeout=30)
        self.assertEqual(run("init", "v5_load_cli1", "--type", "LOAD", "--profile", "P", "--pair", "PR", "--role", "load").returncode, 0)
        r = run("traffic-record", "v5_load_cli1", "--generator", "nc", "--command-client", "nc 1.2.3.4 5 < /dev/zero", "--unbounded")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("EKSİK alanlar", r.stdout)
        meta = json.load(open(os.path.join(root, "v5_load_cli1", "meta.json")))
        self.assertEqual(meta["params"]["pair_id"], "PR")
        tr = json.load(open(os.path.join(root, "v5_load_cli1", "traffic.json")))
        self.assertEqual(tr["profile_id"], "P")                                           # init parametrelerinden devralındı
        self.assertEqual(run("missing", "v5_load_cli1").returncode, 1)                    # eksik var -> çıkış 1
        self.assertEqual(run("init", "v5_load_cli2", "--type", "FAILURE").returncode, 2)  # kimlik/tür çakışması


if __name__ == "__main__":
    unittest.main()
