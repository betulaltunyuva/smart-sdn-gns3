"""
Smart SDN (GNS3) - Dashboard: AI Agent (CatBoost v4, SHADOW) veri okuyucu.

SALT OKUNUR: logs/ai_predictions_v4.jsonl (veya SDN_AI_PRED_PATH) ile
ml/models/catboost_v4.{meta,shadow}.json dosyalarını yalnızca okur. Model
yüklenmez, hiçbir dosyaya yazılmaz, controller/agent'lara dokunulmaz.
Bu modül Streamlit'e bağımlı değildir.
"""
import json
import os
import time
from datetime import datetime, timezone

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRED_PATH = os.environ.get(
    "SDN_AI_PRED_PATH",
    os.path.join(PROJECT_ROOT, "logs", "ai_predictions_v4.jsonl"))
MODEL_DIR = os.path.join(PROJECT_ROOT, "ml", "models")
# Son kayıt bundan eskiyse "canlı" sayılmaz (pencere 5 sn; duraklamalara pay)
LIVE_MAX_AGE_SEC = float(os.environ.get("SDN_AI_LIVE_SEC", "30"))
TAIL_BYTES = 1024 * 1024
MAX_RECORDS = 720          # ~1 saat (5 sn pencere)
LABELS = ["NORMAL", "LOAD", "CONGESTION", "FAILURE", "UNKNOWN"]

REASON_TEXT = {
    "unavailable": "Veri/geçmiş penceresi yetersiz (ısınma ya da eksik "
                   "pencere): model çalıştırılmadı, tahmin uydurulmadı.",
    "low_confidence": "Model güveni eşiğin altında: karar verilmedi "
                      "(yanlış tahmin değildir).",
}


def parse_utc(text):
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def _normalize(rec):
    """Kaydı doğrular; geçersizse None. Tahmin uydurulmaz."""
    if not isinstance(rec, dict):
        return None
    ts = parse_utc(rec.get("predicted_at_utc"))
    label = rec.get("predicted_label")
    if ts is None or label not in LABELS:
        return None
    conf = rec.get("confidence")
    conf = float(conf) if isinstance(conf, (int, float)) else None
    status = rec.get("status")
    if label == "UNKNOWN":
        kind = "unavailable" if status != "ok" else "low_confidence"
    else:
        kind = "ok"
    return {"t": ts, "window": rec.get("window_start_utc"), "label": label,
            "model_label": rec.get("model_label"), "confidence": conf,
            "status": status, "kind": kind, "reason": rec.get("reason") or "",
            "assessment": rec.get("assessment"),
            "rule_failure": bool(rec.get("rule_confirmed_failure")),
            "mode": rec.get("mode"), "advisory": rec.get("advisory_only"),
            "model": rec.get("model"),
            "probs": rec.get("probabilities") if isinstance(
                rec.get("probabilities"), dict) else None}


def load_predictions(path=PRED_PATH, max_records=MAX_RECORDS):
    """(kayıtlar eski→yeni, hata|None, geçersiz_satır_sayısı, dosya_mtime)."""
    try:
        st = os.stat(path)
        with open(path, "rb") as f:
            if st.st_size > TAIL_BYTES:
                f.seek(st.st_size - TAIL_BYTES)
                f.readline()            # yarım satırı at
            raw = f.read().decode("utf-8", "replace")
    except FileNotFoundError:
        return [], "Tahmin dosyası yok: %s" % path, 0, None
    except OSError as e:
        return [], "Tahmin dosyası okunamadı: %s" % e, 0, None
    recs, bad = [], 0
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = _normalize(json.loads(line))
        except ValueError:
            rec = None
        if rec is None:
            bad += 1
        else:
            recs.append(rec)
    recs.sort(key=lambda r: r["t"])
    return recs[-max_records:], None, bad, st.st_mtime


def freshness(recs, now=None):
    """LIVE | ARCHIVE | NONE ve son kaydın yaşı (sn)."""
    if not recs:
        return "NONE", None
    age = max(0.0, (now or time.time()) - recs[-1]["t"])
    return ("LIVE" if age <= LIVE_MAX_AGE_SEC else "ARCHIVE"), age


def _read_json(path):
    try:
        with open(path, "r") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def model_info():
    """Model künyesi (yalnızca meta dosyalarından). Eksik alan None."""
    meta = _read_json(os.path.join(MODEL_DIR, "catboost_v4.meta.json"))
    shadow = _read_json(os.path.join(MODEL_DIR, "catboost_v4.shadow.json"))
    logo = ((meta.get("evaluation") or {}).get("P3_logo_all49") or {})
    sha = meta.get("model_sha256")
    return {"available": bool(meta),
            "classes": meta.get("classes_order"),
            "n_features": meta.get("n_features"),
            "n_train": meta.get("n_train_rows"),
            "n_groups": meta.get("n_groups"),
            "threshold": shadow.get("unknown_threshold"),
            "sha": sha[:12] if isinstance(sha, str) else None,
            "offline_ba": logo.get("balanced_accuracy"),
            "offline_f1": logo.get("macro_f1")}


def summarize(recs):
    counts = {l: 0 for l in LABELS}
    low = unavail = 0
    for r in recs:
        counts[r["label"]] += 1
        if r["kind"] == "low_confidence":
            low += 1
        elif r["kind"] == "unavailable":
            unavail += 1
    return {"counts": counts, "total": len(recs), "low_conf": low,
            "unavailable": unavail}
