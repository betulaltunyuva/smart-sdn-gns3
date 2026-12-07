"""Aşama 10 - deney kayıt/doğrulama aracı offline testi (ağ/GNS3/Docker YOK; hiçbir komut çalıştırılmaz).
Çalıştırma: python3 -m unittest -v tests.test_experiment_record_offline"""
import csv
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest

from utils import experiment_record as er
from utils import dataset_labels as dl

T0 = dt.datetime(2026, 12, 7, 10, 0, 0, tzinfo=dt.timezone.utc)


def at(sec):
    return er.iso(T0 + dt.timedelta(seconds=sec))


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)

    def mark(self, i, ev, sec):
        return er.cmd_mark(i, ev, at=at(sec), root=self.root)

    def failure_run(self, i="v5_fail_t1", resume=True, events=True, port=True, ping=True, finalize=True):
        er.cmd_init(i, "FAILURE", {"link": "a6e4:17<->ee18:4"}, self.root)
        seq = [("exp_start", 0), ("ping_start", 2), ("suspend_before", 60), ("suspend_after", 62), ("resume_before", 130),
               ("resume_after", 133), ("ping_end", 200), ("exp_end", 205)]
        for ev, s in seq:
            if ev.startswith("resume") and not resume:
                continue
            self.mark(i, ev, s)
        d = er.exp_dir(i, self.root)
        if port:
            src = os.path.join(self.root, "port.csv")
            with open(src, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["timestamp_utc", "experiment_id", "dpid", "port_no"])
                for k in range(-60, 270, 5):
                    for p in range(59):
                        w.writerow([er.iso(T0 + dt.timedelta(seconds=k + 0.9)), i, "1", str(p)])
            er.cmd_slice(i, port_csv=src, root=self.root)
        if events:
            ev_src = os.path.join(self.root, "ev.jsonl")
            with open(ev_src, "w") as f:
                for name, s in (("LINK_DOWN", 69.0), ("LINK_FAILURE", 69.01), ("LINK_UP", 130.5)):
                    f.write(json.dumps({"event": name, "t_epoch": (T0 + dt.timedelta(seconds=s)).timestamp(), "experiment_id": i}) + "\n")
            er.cmd_slice(i, events=ev_src, root=self.root)
        if ping:
            pf = os.path.join(self.root, "ping.txt")
            with open(pf, "w") as f:
                f.write("PING 10.0.0.102 (10.0.0.102): 56 data bytes\n")
                for s in range(0, 100):
                    if 60 <= s <= 66:
                        continue
                    f.write("64 bytes from 10.0.0.102: seq=%d ttl=64 time=5.1 ms\n" % s)
                f.write("--- ping statistics ---\n100 packets transmitted, 93 packets received, 7%% packet loss\n")
            er.cmd_ping_ingest(i, pf, root=self.root)
        if finalize:
            er.cmd_finalize(i, self.root)
        return d


class IdAndMarks(Base):
    def test_empty_or_stray_ids_rejected(self):
        for bad in ("", None, "_up", "a", "ab", "has space", "x/y", ".hidden"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                er.cmd_init(bad, "NORMAL", root=self.root)
        with self.assertRaises(ValueError):
            er.cmd_mark("", "exp_start", root=self.root)
        self.assertEqual(os.listdir(self.root), [])           # hiçbir şey yaratılmadı

    def test_init_no_overwrite_and_type_checked(self):
        er.cmd_init("v5_n_t1", "NORMAL", root=self.root)
        with self.assertRaises(ValueError):
            er.cmd_init("v5_n_t1", "NORMAL", root=self.root)
        with self.assertRaises(ValueError):
            er.cmd_init("v5_n_t2", "BOGUS", root=self.root)

    def test_marks_vocabulary_and_duplicates(self):
        er.cmd_init("v5_f_t1", "FAILURE", root=self.root)
        with self.assertRaises(ValueError):
            er.cmd_mark("v5_f_t1", "suspendd", root=self.root)
        rec, warn = er.cmd_mark("v5_f_t1", "suspend_before", root=self.root)
        self.assertEqual(warn, [])
        self.assertTrue(rec["t_utc"].endswith("Z"))
        with self.assertRaises(ValueError):                   # aynı eylem iki kez kaydedilemez
            er.cmd_mark("v5_f_t1", "suspend_before", root=self.root)
        _, warn = er.cmd_mark("v5_f_t1", "tc_apply_before", root=self.root)
        self.assertTrue(warn)                                 # FAILURE'da tc beklenmiyor

    def test_backfilled_flag_and_naive_time_rejected(self):
        er.cmd_init("v5_f_t2", "FAILURE", root=self.root)
        rec, _ = er.cmd_mark("v5_f_t2", "resume_after", at="2026-12-07T10:00:00Z", root=self.root)
        self.assertTrue(rec["backfilled"])
        with self.assertRaises(ValueError):
            er.cmd_mark("v5_f_t2", "exp_end", at="2026-12-07T10:00:00", root=self.root)


class Verify(Base):
    def test_complete_failure_run_verifies(self):
        self.failure_run()
        rep = er.verify("v5_fail_t1", root=self.root, project_root=self.root)
        errs = [i for i in rep["items"] if i["level"] == "ERROR"]
        self.assertTrue(rep["ok"], errs)

    def test_missing_resume_is_error(self):
        self.failure_run(resume=False)
        rep = er.verify("v5_fail_t1", root=self.root, project_root=self.root)
        self.assertFalse(rep["ok"])
        self.assertTrue(any(i["code"] == "mark_missing" and "resume" in i["msg"] for i in rep["items"]))

    def test_wrong_suspend_no_link_down_is_error(self):
        d = self.failure_run(events=False)
        ev = os.path.join(self.root, "ev2.jsonl")
        with open(ev, "w") as f:                               # suspend sonrası Controller hiçbir şey görmedi (v4_fail_t2 benzeri)
            f.write(json.dumps({"event": "LINK_UP", "t_epoch": (T0 + dt.timedelta(seconds=10)).timestamp(), "experiment_id": "v5_fail_t1"}) + "\n")
        er.cmd_slice("v5_fail_t1", events=ev, root=self.root)
        er.cmd_finalize("v5_fail_t1", self.root)
        rep = er.verify("v5_fail_t1", root=self.root, project_root=self.root)
        self.assertFalse(rep["ok"])
        self.assertTrue(any(i["code"] == "no_link_down" for i in rep["items"]))

    def test_tamper_after_finalize_detected(self):
        d = self.failure_run()
        with open(os.path.join(d, "marks.jsonl"), "a") as f:
            f.write("\n")
        rep = er.verify("v5_fail_t1", root=self.root, project_root=self.root)
        self.assertFalse(rep["ok"])
        self.assertTrue(any(i["code"] == "file_modified" for i in rep["items"]))

    def test_order_violation_and_short_baseline(self):
        er.cmd_init("v5_f_t9", "FAILURE", root=self.root)
        for ev, s in (("exp_start", 0), ("ping_start", 1), ("suspend_before", 10), ("suspend_after", 12), ("resume_before", 5),
                      ("resume_after", 6), ("ping_end", 30), ("exp_end", 31)):
            self.mark("v5_f_t9", ev, s)
        rep = er.verify("v5_f_t9", root=self.root, project_root=self.root)
        codes = {i["code"] for i in rep["items"]}
        self.assertIn("mark_order", codes)
        self.assertIn("short_baseline", codes)

    def test_normal_must_be_clean_and_congestion_needs_drop_evidence(self):
        er.cmd_init("v5_n_t3", "NORMAL", root=self.root)
        er.cmd_mark("v5_n_t3", "suspend_before", at=at(1), root=self.root)
        rep = er.verify("v5_n_t3", root=self.root, project_root=self.root)
        self.assertTrue(any(i["code"] == "mark_forbidden" for i in rep["items"]))
        er.cmd_init("v5_c_t1", "CONGESTION", root=self.root)
        tc = os.path.join(self.root, "tc.txt")
        with open(tc, "w") as f:
            f.write("qdisc tbf 30: rate 1Mbit\n Sent 100 bytes 10 pkt (dropped 0, overlimits 0)\n")
        er.cmd_attach("v5_c_t1", "tc_after", tc, self.root)
        rep = er.verify("v5_c_t1", root=self.root, project_root=self.root)
        self.assertTrue(any(i["code"] == "no_drop_evidence" for i in rep["items"]))

    def test_stray_root_files_warned(self):
        self.failure_run()
        with open(os.path.join(self.root, "_up.txt"), "w") as f:
            f.write("x")
        rep = er.verify("v5_fail_t1", root=self.root, project_root=self.root)
        self.assertTrue(any(i["code"] == "stray_files" for i in rep["items"]))


class PingSliceAnnotations(Base):
    def test_ping_formats_and_loss_and_time_basis(self):
        busy = os.path.join(self.root, "b.txt")
        with open(busy, "w") as f:
            f.write("64 bytes from 1.1.1.1: seq=0 ttl=64 time=5.0 ms\n64 bytes from 1.1.1.1: seq=2 ttl=64 time=7.0 ms\n"
                    "--- x ping statistics ---\n3 packets transmitted, 2 packets received, 33% packet loss\n")
        recs, complete = er.parse_ping(busy, T0, 1.0)
        self.assertEqual([r["lost"] for r in recs], [False, True, False])
        self.assertEqual(recs[1]["time_basis"], "ping_start+seq*interval")     # türetilmiş zaman açıkça işaretli
        ipu = os.path.join(self.root, "i.txt")
        with open(ipu, "w") as f:
            f.write("[1796573000.5] 64 bytes from 1.1.1.1: icmp_seq=1 ttl=64 time=0.045 ms\n")
        recs, complete = er.parse_ping(ipu, None, 1.0)
        self.assertEqual(recs[0]["time_basis"], "unknown")                      # seq 0 yok -> lost, zaman bilinmiyor
        self.assertEqual(recs[1]["time_basis"], "epoch_prefix")
        self.assertFalse(complete)

    def test_slice_does_not_modify_source_and_records_hash(self):
        d = self.failure_run(finalize=False)
        src = os.path.join(self.root, "port.csv")
        before = er.sha256_file(src)
        info = er.cmd_slice("v5_fail_t1", port_csv=src, root=self.root)
        self.assertEqual(er.sha256_file(src), before)
        self.assertEqual(info["port_csv"]["source_sha256_of_those_bytes"], before)
        self.assertGreater(info["port_csv"]["rows_kept"], 0)

    def test_plan_annotations_loadable_by_dataset_labels(self):
        self.failure_run()
        p, (a, b, label) = er.plan_annotations("v5_fail_t1", 3.0, self.root)
        ann = dl.load_annotations(p)                           # mevcut doğrulayıcıdan geçer
        self.assertEqual(ann[0]["label"], "FAILURE")
        self.assertEqual(er.iso(a), at(62 + 3))                # suspend_after + pay
        self.assertEqual(er.iso(b), at(130 - 3))               # resume_before - pay
        er.cmd_init("v5_f_t8", "FAILURE", root=self.root)
        er.cmd_mark("v5_f_t8", "suspend_after", at=at(1), root=self.root)
        with self.assertRaises(ValueError):                    # Resume kaydı yok -> uydurma aralık YOK
            er.plan_annotations("v5_f_t8", 3.0, self.root)

    def test_controller_env_only_prints_and_validates_id(self):
        env = dict(er.controller_env("v5_fail_t1", self.root))
        self.assertEqual(env["SDN_DATASET_EXPERIMENT"], "v5_fail_t1")
        self.assertTrue(env["SDN_DATASET_STOP_FILE"].endswith("v5_fail_t1.STOP"))
        self.assertTrue(env["SDN_EVENT_LOG_PATH"].endswith("v5_fail_t1.events.jsonl"))
        with self.assertRaises(ValueError):
            er.controller_env("", self.root)
        self.assertEqual(os.listdir(self.root), [])                # hiçbir klasör/dosya oluşturmadı

    def test_check_controller_reads_proc_only(self):
        proc = os.path.join(self.root, "proc")
        os.makedirs(os.path.join(proc, "123"))
        with open(os.path.join(proc, "123", "cmdline"), "wb") as f:
            f.write(b"/usr/bin/python3\0/usr/bin/osken-manager\0--observe-links\0controller/sdn_controller.py\0")
        with open(os.path.join(proc, "123", "environ"), "wb") as f:
            f.write(b"SDN_DATASET=1\0SDN_DATASET_EXPERIMENT=old_id\0")
        res = er.cmd_check_controller("new_id", proc=proc)
        self.assertEqual(len(res), 1)
        msgs = " ".join(res[0]["issues"])
        self.assertIn("old_id", msgs)
        self.assertIn("SDN_EVENT_LOG kapalı", msgs)
        self.assertIn("durdurma denetimi yok", msgs)


if __name__ == "__main__":
    unittest.main()
