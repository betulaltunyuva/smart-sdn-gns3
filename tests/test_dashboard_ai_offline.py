"""
Dashboard AI Agent (CatBoost v4 SHADOW) okuyucusu - offline test.

GNS3/Controller/Streamlit gerekmez. Doğrulananlar: salt okunur okuma,
bozuk satırların atlanması, UNKNOWN türlerinin ayrımı, canlı/arşiv ayrımı,
dosya yok/boş durumu, kaynak dosyanın değişmemesi.

Çalıştırma: python3 -m unittest -v tests.test_dashboard_ai_offline
"""
import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "dashboard"))
import ai_reader as ar  # noqa: E402


def rec(ts, label, status="ok", conf=0.95, model_label=None):
    return {"advisory_only": True, "mode": "shadow", "model": "catboost_v4",
            "predicted_at_utc": datetime.fromtimestamp(
                ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "predicted_label": label, "status": status, "confidence": conf,
            "model_label": model_label or (label if label != "UNKNOWN"
                                           else None),
            "rule_confirmed_failure": False, "reason": ""}


class AiReaderTest(unittest.TestCase):
    def write(self, lines):
        fd, p = tempfile.mkstemp(suffix=".jsonl")
        os.close(fd)
        self.addCleanup(os.remove, p)
        with open(p, "w") as f:
            f.write("\n".join(lines) + "\n")
        return p

    def test_missing_and_empty(self):
        recs, err, bad, _ = ar.load_predictions("/nonexistent/x.jsonl")
        self.assertEqual(recs, [])
        self.assertIn("yok", err)
        recs, err, bad, _ = ar.load_predictions(self.write([""]))
        self.assertEqual((recs, err), ([], None))
        self.assertEqual(ar.freshness([]), ("NONE", None))

    def test_bad_lines_skipped_and_unknown_kinds(self):
        now = time.time()
        p = self.write([
            json.dumps(rec(now - 20, "UNKNOWN", "unavailable", None)),
            "{bozuk json",
            json.dumps({"predicted_label": "X", "predicted_at_utc": "?"}),
            json.dumps(rec(now - 10, "UNKNOWN", "ok", 0.6, "NORMAL")),
            json.dumps(rec(now - 5, "NORMAL")),
        ])
        recs, err, bad, _ = ar.load_predictions(p)
        self.assertEqual((len(recs), bad, err), (3, 2, None))
        self.assertEqual([r["kind"] for r in recs],
                         ["unavailable", "low_confidence", "ok"])
        s = ar.summarize(recs)
        self.assertEqual((s["low_conf"], s["unavailable"]), (1, 1))
        self.assertEqual(recs[1]["model_label"], "NORMAL")

    def test_live_vs_archive(self):
        now = time.time()
        live = [ar._normalize(rec(now - 3, "NORMAL"))]
        old = [ar._normalize(rec(now - 86400, "FAILURE"))]
        self.assertEqual(ar.freshness(live)[0], "LIVE")
        self.assertEqual(ar.freshness(old)[0], "ARCHIVE")

    def test_read_only(self):
        p = self.write([json.dumps(rec(time.time(), "LOAD"))])
        before = (hashlib.sha256(open(p, "rb").read()).hexdigest(),
                  os.stat(p).st_mtime_ns)
        ar.load_predictions(p)
        after = (hashlib.sha256(open(p, "rb").read()).hexdigest(),
                 os.stat(p).st_mtime_ns)
        self.assertEqual(before, after)

    def test_model_info_no_crash(self):
        info = ar.model_info()
        self.assertIn("available", info)


if __name__ == "__main__":
    unittest.main()
