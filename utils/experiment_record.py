"""
Smart SDN (GNS3) - Aşama 10: manuel deneyler için hafif KAYIT ve DOĞRULAMA aracı

Bu araç hiçbir deneyi YÜRÜTMEZ: GNS3'e, Docker'a, Controller'a veya ağa dokunmaz, komut çalıştırmaz. Operatörün
elle yaptığı adımları (Suspend/Resume, LOAD, tc, ping) UTC damgasıyla kaydeder ve sonradan doğrular.
Yalnızca standart kütüphane. Her alt komut kısa sürer; ölçüm sırasında Controller/host'a yük bindirmez.

  init    <ID> --type NORMAL|LOAD|CONGESTION|FAILURE [--param k=v ...]   deney klasörü + meta.json
  mark    <ID> <OLAY> [--note ..] [--at ISO]                              UTC damgalı eylem kaydı (marks.jsonl)
  attach  <ID> --kind KIND DOSYA                                          dosyayı kopyalar + SHA-256 kaydı
  ping-ingest <ID> DOSYA [--interval 1]                                   ping çıktısı -> ping.jsonl + özet
  slice   <ID> --port-csv/--events/--link-telemetry DOSYA                 ham büyük dosyadan YALNIZ deney aralığını kopyalar
  finalize <ID>                                                           manifest.json (dosya bütünlüğü)
  verify  <ID> [--strict]                                                 kurallar + bütünlük; hata varsa çıkış kodu 1
  plan-annotations <ID> [--margin 3]                                      dataset_labels.py uyumlu anotasyon önerisi
  controller-env <ID>                                                     Controller için export SDN_* satırlarını BASAR (çalıştırmaz)
  check-controller [--expect-id ID]                                       çalışan osken-manager'ın SDN_* ortamını OKUR (kill yok)
  status  <ID>
  --- v2 (kayıt şeması 2) ---
  traffic-record <ID> --generator .. --command-client ".." [--target-mbps R | --unbounded] ...   traffic.json (komut tam metin)
  tc-record      <ID> --rate-kbit N [--command ..]                                                tc.json (beyan edilen sınır)
  topology       <ID> [--ovs-map 8f46=OpenvSwitch-1]                                              topology.json (düğüm/bağlantı/port/zaman çizelgesi)
  summarize      <ID>                                                                             record.json (birleşik; eksikler `missing`)
  missing        <ID>                                                                             eksik metadata listesi (varsa çıkış kodu 1)
  compare <LOAD_ID> <CONG_ID>                                                                     LOAD<->CONGESTION karşılaştırılabilirlik hükmü

Kimlik doğrulama: boş/bozuk kimlik REDDEDİLİR (önceki deneyde boş kabuk değişkeni kök dizinde `_up.txt` gibi
başıboş dosyalar üretmişti).
"""

import argparse
import csv
import datetime
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys

TYPES = ("NORMAL", "LOAD", "CONGESTION", "FAILURE")
MARKS = ("exp_start", "exp_end", "ping_start", "ping_end", "load_start", "load_end",
         "tc_apply_before", "tc_apply_after", "tc_clear_before", "tc_clear_after",
         "suspend_before", "suspend_after", "resume_before", "resume_after", "note")
REQUIRED = {
    "NORMAL": ("exp_start", "ping_start", "ping_end", "exp_end"),
    "LOAD": ("exp_start", "ping_start", "load_start", "load_end", "ping_end", "exp_end"),
    "CONGESTION": ("exp_start", "ping_start", "load_start", "tc_apply_before", "tc_apply_after", "tc_clear_before",
                   "tc_clear_after", "load_end", "ping_end", "exp_end"),
    "FAILURE": ("exp_start", "ping_start", "suspend_before", "suspend_after", "resume_before", "resume_after",
                "ping_end", "exp_end"),
}
FORBIDDEN = {   # türe ait olmayan eylemler (ör. NORMAL temiz taban çizgisi olmalı)
    "NORMAL": ("load_start", "load_end", "tc_apply_before", "tc_apply_after", "tc_clear_before", "tc_clear_after",
               "suspend_before", "suspend_after", "resume_before", "resume_after"),
    "LOAD": ("tc_apply_before", "tc_apply_after", "tc_clear_before", "tc_clear_after", "suspend_before",
             "suspend_after", "resume_before", "resume_after"),
    "CONGESTION": ("suspend_before", "suspend_after", "resume_before", "resume_after"),
    "FAILURE": ("tc_apply_before", "tc_apply_after", "tc_clear_before", "tc_clear_after"),
}
ATTACH_KINDS = ("tc_before", "tc_after", "tc_restored", "traffic", "traffic_result", "receiver_bytes", "state_snapshot", "other")
TYPE_HINTS = (("normal", "NORMAL"), ("load", "LOAD"), ("cong", "CONGESTION"), ("fail", "FAILURE"))   # kimlik adı ipuçları
RECORD_SCHEMA = 2
GEN_TOL_REL = 0.15            # LOAD gerçek hız / hedef hız toleransı (karşılaştırma denetimi)
TC_TOL_REL = 1.02             # CONGESTION gerçek hız <= tc sınırı * 1.02
MIN_COMPARE_TARGET_TOL_S = 5.0
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$")
MIN_BASELINE_SEC = 30        # eylemden önce (geçmiş özellikler 30 sn ister)
MIN_TAIL_SEC = 30            # eylemden sonra
_PING_RE = re.compile(r"(?:^\[(?P<ep>[0-9.]+)\]\s*)?.*?(?:icmp_)?seq=(?P<seq>\d+).*?time=(?P<rtt>[0-9.]+)\s*ms")


# ---------------------------------------------------------------- yardımcılar
def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def iso(dt):
    return dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def parse_iso(s):
    s = (s or "").strip()
    if not s:
        raise ValueError("boş zaman damgası")
    d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError("zaman dilimi yok (UTC 'Z' gerekli): %r" % s)
    return d.astimezone(datetime.timezone.utc)


def sha256_file(path, limit=None):
    h, n = hashlib.sha256(), 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20 if limit is None else min(1 << 20, limit - n))
            if not chunk:
                break
            h.update(chunk)
            n += len(chunk)
            if limit is not None and n >= limit:
                break
    return h.hexdigest()


def count_lines(path):
    with open(path, "rb") as f:
        return sum(1 for _ in f)


def root_dir(env=None):
    return (env or os.environ).get("SDN_EXPERIMENT_ROOT") or os.path.join("datasets", "manual_runs")


def exp_dir(exp_id, root=None):
    if not isinstance(exp_id, str) or not ID_RE.match(exp_id):
        raise ValueError("geçersiz deney kimliği %r (boş olamaz; harf/rakam/_/./- , 3-64 karakter)" % (exp_id,))
    return os.path.join(root or root_dir(), exp_id)


def _read_jsonl(path):
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if ln:
                out.append(json.loads(ln))
    return out


def _write_json(path, doc):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_meta(d):
    p = os.path.join(d, "meta.json")
    if not os.path.exists(p):
        raise ValueError("deney yok (önce init): %s" % d)
    return _read_json(p)


def _sh(cmd, timeout=2):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception:
        return None


# ---------------------------------------------------------------- komutlar
def id_type_hint(exp_id):
    """Kimlik adındaki tür ipucu (tek ve açıksa). 'v5_load_t1' -> LOAD; belirsiz/ipucu yok -> None."""
    low = exp_id.lower()
    hits = {t for k, t in TYPE_HINTS if re.search(r"(^|[_.-])%s" % k, low)}
    return next(iter(hits)) if len(hits) == 1 else None


def cmd_init(exp_id, typ, params=None, root=None):
    d = exp_dir(exp_id, root)
    if typ not in TYPES:
        raise ValueError("tür şunlardan biri olmalı: %s" % ", ".join(TYPES))
    hint = id_type_hint(exp_id)
    if hint and hint != typ:
        raise ValueError("kimlik %r %s ipucu veriyor ama tür %s: karışıklığı önlemek için reddedildi" % (exp_id, hint, typ))
    base = root or root_dir()
    if os.path.isdir(base):
        clash = [n for n in os.listdir(base) if n.lower() == exp_id.lower() and n != exp_id]
        if clash:
            raise ValueError("kimlik büyük/küçük harf farkıyla mevcut %s ile çakışıyor" % clash)
    if os.path.exists(d):
        raise ValueError("deney zaten var, üzerine yazılmaz: %s" % d)
    os.makedirs(os.path.join(d, "raw"))
    meta = {"schema": 1, "experiment_id": exp_id, "type": typ, "params": dict(params or {}),
            "created_utc": iso(now_utc()), "host": socket.gethostname(),
            "git_commit": _sh(["git", "rev-parse", "--short", "HEAD"]),
            "ntp_synchronized": _sh(["timedatectl", "show", "-p", "NTPSynchronized", "--value"]),
            "required_marks": list(REQUIRED[typ]),
            "record_schema": RECORD_SCHEMA,
            "reminder": "Controller bu kimlikle başlatılmalı: SDN_DATASET_EXPERIMENT=%s (check-controller ile doğrulayın)" % exp_id}
    _write_json(os.path.join(d, "meta.json"), meta)
    return d, meta


def cmd_mark(exp_id, event, note=None, at=None, root=None):
    d = exp_dir(exp_id, root)
    meta = load_meta(d)
    if event not in MARKS:
        raise ValueError("bilinmeyen olay %r; geçerli: %s" % (event, ", ".join(MARKS)))
    if (note is None or not str(note).strip()) and event == "note":
        raise ValueError("note için metin gerekli")
    marks = _read_jsonl(os.path.join(d, "marks.jsonl"))
    if event != "note" and any(m["event"] == event for m in marks):
        raise ValueError("%s zaten kaydedilmiş (tekrar kayıt reddedildi; yeniden yapılan eylem için yeni deney açın)" % event)
    t = parse_iso(at) if at else now_utc()
    rec = {"seq": len(marks) + 1, "event": event, "t_utc": iso(t), "backfilled": bool(at), "note": note,
           "recorded_utc": iso(now_utc())}
    warn = []
    if event in FORBIDDEN[meta["type"]]:
        warn.append("%s bu deney türü (%s) için beklenmiyor" % (event, meta["type"]))
    with open(os.path.join(d, "marks.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec, warn


def cmd_attach(exp_id, kind, src, root=None):
    d = exp_dir(exp_id, root)
    load_meta(d)
    if kind not in ATTACH_KINDS:
        raise ValueError("kind şunlardan biri olmalı: %s" % ", ".join(ATTACH_KINDS))
    if not os.path.isfile(src):
        raise ValueError("dosya yok: %s" % src)
    dest = os.path.join(d, "raw", "%s__%s" % (kind, os.path.basename(src)))
    if os.path.exists(dest):
        raise ValueError("zaten ekli: %s" % dest)
    shutil.copy2(src, dest)
    att = os.path.join(d, "attachments.json")
    doc = _read_json(att) if os.path.exists(att) else []
    doc.append({"kind": kind, "file": os.path.relpath(dest, d), "source": os.path.abspath(src),
                "sha256": sha256_file(dest), "bytes": os.path.getsize(dest), "attached_utc": iso(now_utc())})
    _write_json(att, doc)
    return dest


def parse_ping(path, start=None, interval=1.0):
    """Ping çıktısı -> kayıtlar. Zaman: satır başı [epoch] (ping -D) varsa kesin; yoksa ping_start + seq*interval
    (TÜRETİLMİŞ; time_basis ile işaretlenir). Gelmeyen seq'ler lost=true. Gönderilen adet özet satırdan, yoksa max seq+1."""
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read().splitlines()
    got, sent = {}, None
    for ln in text:
        m = _PING_RE.search(ln)
        if m:
            got[int(m.group("seq"))] = (float(m.group("rtt")), float(m.group("ep")) if m.group("ep") else None)
        s = re.search(r"(\d+) packets transmitted", ln)
        if s:
            sent = int(s.group(1))
    total = sent if sent is not None else (max(got) + 1 if got else 0)
    recs = []
    for seq in range(total):
        r = got.get(seq)
        ep = r[1] if r else None
        if ep is not None:
            t, basis = datetime.datetime.fromtimestamp(ep, datetime.timezone.utc), "epoch_prefix"
        elif start is not None:
            t, basis = start + datetime.timedelta(seconds=seq * interval), "ping_start+seq*interval"
        else:
            t, basis = None, "unknown"
        recs.append({"seq": seq, "rtt_ms": r[0] if r else None, "lost": r is None,
                     "t_utc": iso(t) if t else None, "time_basis": basis})
    summ_complete = sent is not None
    return recs, summ_complete


def cmd_ping_ingest(exp_id, src, interval=1.0, root=None):
    d = exp_dir(exp_id, root)
    load_meta(d)
    marks = {m["event"]: m for m in _read_jsonl(os.path.join(d, "marks.jsonl"))}
    start = parse_iso(marks["ping_start"]["t_utc"]) if "ping_start" in marks else None
    recs, complete = parse_ping(src, start, interval)
    if not recs:
        raise ValueError("ping çıktısında kayıt bulunamadı: %s" % src)
    shutil.copy2(src, os.path.join(d, "raw", "ping__" + os.path.basename(src)))
    with open(os.path.join(d, "ping.jsonl"), "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")
    rtts = [r["rtt_ms"] for r in recs if not r["lost"]]
    summ = {"sent": len(recs), "received": len(rtts), "loss_pct": round(100.0 * (len(recs) - len(rtts)) / len(recs), 2),
            "rtt_avg_ms": round(sum(rtts) / len(rtts), 3) if rtts else None, "rtt_max_ms": max(rtts) if rtts else None,
            "summary_line_present": complete, "time_basis": sorted(set(r["time_basis"] for r in recs)),
            "interval_assumed_s": interval}
    _write_json(os.path.join(d, "ping_summary.json"), summ)
    return summ


def _window(d, pad=60):
    marks = {m["event"]: m for m in _read_jsonl(os.path.join(d, "marks.jsonl"))}
    if "exp_start" not in marks or "exp_end" not in marks:
        raise ValueError("slice için exp_start ve exp_end işaretleri gerekli")
    p = datetime.timedelta(seconds=pad)
    return parse_iso(marks["exp_start"]["t_utc"]) - p, parse_iso(marks["exp_end"]["t_utc"]) + p


def cmd_slice(exp_id, port_csv=None, events=None, link_telemetry=None, pad=60, root=None):
    """Büyük/sürekli büyüyen ham dosyalardan YALNIZ deney aralığı (±pad sn) kopyalanır; kaynak dosya değiştirilmez.
    Kaynak için okunan bayt sayısı ve bu bayt aralığının SHA-256'sı kaydedilir (dosya sonra büyüse bile doğrulanabilir)."""
    d = exp_dir(exp_id, root)
    load_meta(d)
    t0, t1 = _window(d, pad)
    out = {}
    if port_csv:
        size = os.path.getsize(port_csv)                      # okuma anındaki boyut
        n_in = n_out = 0
        dest = os.path.join(d, "port_metrics_slice.csv")
        with open(port_csv, newline="", encoding="utf-8", errors="replace") as src, \
                open(dest, "w", newline="", encoding="utf-8") as dst:
            rd, wr = csv.reader(src), csv.writer(dst, lineterminator="\n")
            header = next(rd)
            wr.writerow(header)
            ti = header.index("timestamp_utc")
            ei = header.index("experiment_id") if "experiment_id" in header else None
            foreign = 0
            for row in rd:
                n_in += 1
                try:
                    t = parse_iso(row[ti])
                except (ValueError, IndexError):
                    continue
                if ei is not None and row[ei] and row[ei] != exp_id:
                    foreign += 1                     # başka deney kimliği: karışmaması için dilime ALINMAZ, sayılır
                    continue
                if t0 <= t <= t1:
                    wr.writerow(row)
                    n_out += 1
        out["port_csv"] = {"source": os.path.abspath(port_csv), "source_bytes_at_read": size,
                           "source_sha256_of_those_bytes": sha256_file(port_csv, limit=size), "rows_scanned": n_in,
                           "rows_kept": n_out, "rows_foreign_experiment_excluded": foreign, "columns": header,
                           "window_utc": [iso(t0), iso(t1)]}
    for key, src, name in (("events", events, "events.jsonl"), ("link_telemetry", link_telemetry, "link_telemetry.jsonl")):
        if not src:
            continue
        kept = n = foreign = 0
        with open(src, encoding="utf-8") as s, open(os.path.join(d, name), "w", encoding="utf-8") as o:
            for ln in s:
                n += 1
                try:
                    obj = json.loads(ln)
                    t = datetime.datetime.fromtimestamp(obj["t_epoch"], datetime.timezone.utc)
                except (ValueError, KeyError):
                    continue
                if obj.get("experiment_id") and obj["experiment_id"] != exp_id:
                    foreign += 1
                    continue
                if t0 <= t <= t1:
                    o.write(ln)
                    kept += 1
        out[key] = {"source": os.path.abspath(src), "lines_scanned": n, "lines_kept": kept, "lines_foreign_experiment_excluded": foreign}
    _write_json(os.path.join(d, "slice_info.json"), out)
    return out


def _manifest_files(d):
    skip = {"manifest.json", "verify_report.json"}
    res = {}
    for base, _dirs, files in os.walk(d):
        for fn in sorted(files):
            p = os.path.join(base, fn)
            rel = os.path.relpath(p, d)
            if fn in skip or fn.endswith(".tmp"):
                continue
            res[rel] = {"bytes": os.path.getsize(p), "sha256": sha256_file(p)}
    return res


def cmd_finalize(exp_id, root=None):
    d = exp_dir(exp_id, root)
    load_meta(d)
    try:
        cmd_summarize(exp_id, root)          # birleşik record.json (eksikler `missing` listesinde); manifest'e dahil olur
    except (ValueError, OSError, KeyError):
        pass                                 # kayıt özeti üretilemese de bütünlük manifesti yazılır; verify uyarır
    doc = {"finalized_utc": iso(now_utc()), "files": _manifest_files(d)}
    _write_json(os.path.join(d, "manifest.json"), doc)
    return doc


# ---------------------------------------------------------------- doğrulama
class Report(object):
    def __init__(self):
        self.items = []

    def add(self, level, code, msg):
        self.items.append({"level": level, "code": code, "msg": msg})

    def errors(self):
        return [i for i in self.items if i["level"] == "ERROR"]


def _tc_drops(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        txt = f.read()
    ds = [int(x) for x in re.findall(r"dropped (\d+)", txt)]
    return max(ds) if ds else None


def verify(exp_id, strict=False, root=None, project_root=None):
    d = exp_dir(exp_id, root)
    meta = load_meta(d)
    typ, rep = meta["type"], Report()
    marks_list = _read_jsonl(os.path.join(d, "marks.jsonl"))
    marks = {m["event"]: parse_iso(m["t_utc"]) for m in marks_list if m["event"] != "note"}
    for r in REQUIRED[typ]:
        if r not in marks:
            rep.add("ERROR", "mark_missing", "zorunlu işaret yok: %s (ör. Resume zamanı kaydedilmemiş deney etiketlenemez)" % r)
    for f in FORBIDDEN[typ]:
        if f in marks:
            rep.add("ERROR", "mark_forbidden", "%s türünde beklenmeyen eylem: %s" % (typ, f))
    # sıra
    order = [("exp_start", "ping_start"), ("suspend_before", "suspend_after"), ("suspend_after", "resume_before"),
             ("resume_before", "resume_after"), ("tc_apply_before", "tc_apply_after"), ("tc_apply_after", "tc_clear_before"),
             ("tc_clear_before", "tc_clear_after"), ("load_start", "load_end"), ("ping_start", "ping_end"),
             ("exp_start", "exp_end"), ("ping_end", "exp_end")]
    for a, b in order:
        if a in marks and b in marks and marks[b] < marks[a]:
            rep.add("ERROR", "mark_order", "%s (%s) %s'den (%s) önce" % (b, iso(marks[b]), a, iso(marks[a])))
    # taban çizgisi / kuyruk süresi
    actions = [marks[k] for k in ("suspend_before", "tc_apply_before", "load_start") if k in marks]
    ends = [marks[k] for k in ("resume_after", "tc_clear_after", "load_end") if k in marks]
    if actions and "exp_start" in marks and min(actions) - marks["exp_start"] < datetime.timedelta(seconds=MIN_BASELINE_SEC):
        rep.add("WARN", "short_baseline", "eylemden önce <%d sn taban çizgisi (geçmiş özellikler eksik kalır)" % MIN_BASELINE_SEC)
    if ends and "exp_end" in marks and marks["exp_end"] - max(ends) < datetime.timedelta(seconds=MIN_TAIL_SEC):
        rep.add("WARN", "short_tail", "eylemden sonra <%d sn kuyruk (toparlanma gözlemi eksik)" % MIN_TAIL_SEC)
    # ping
    ps = os.path.join(d, "ping_summary.json")
    if not os.path.exists(ps):
        rep.add("ERROR" if strict else "WARN", "ping_missing", "ping kaydı yok (ping-ingest)")
    else:
        psum = _read_json(ps)
        if psum["time_basis"] == ["unknown"]:
            rep.add("WARN", "ping_time_unknown", "ping zamanı bilinmiyor (ping_start işareti yok)")
        if typ == "FAILURE" and psum["loss_pct"] == 0:
            rep.add("WARN", "failure_no_loss", "FAILURE'da ping kaybı 0: arıza aktif yolda olmayabilir (kayıt için not düşün)")
        if typ == "NORMAL" and psum["loss_pct"] > 2:
            rep.add("WARN", "normal_loss", "NORMAL'de ping kaybı %%%.1f: taban çizgisi temiz olmayabilir" % psum["loss_pct"])
    # tc kanıtı
    if typ == "CONGESTION":
        att_p = os.path.join(d, "attachments.json")
        tcs = [a for a in (_read_json(att_p) if os.path.exists(att_p) else []) if a["kind"] == "tc_after"]
        if not tcs:
            rep.add("ERROR", "tc_after_missing", "tc_after eki yok: tıkanıklık kanıtı (düşen paket) doğrulanamaz")
        else:
            dr = _tc_drops(os.path.join(d, tcs[0]["file"]))
            if not dr:
                rep.add("ERROR", "no_drop_evidence", "tc çıktısında dropped>0 yok: CONGESTION etiketi kanıtsız")
    # ham veri kapsamı
    pcs = os.path.join(d, "port_metrics_slice.csv")
    if not os.path.exists(pcs):
        rep.add("ERROR", "port_slice_missing", "port_metrics_slice.csv yok (slice --port-csv)")
    elif "exp_start" in marks and "exp_end" in marks:
        buckets, last_t, max_gap = {}, None, 0.0
        with open(pcs, newline="", encoding="utf-8") as f:
            rd = csv.DictReader(f)
            seen = set()
            for row in rd:
                t = parse_iso(row["timestamp_utc"]).timestamp()
                b = int(t // 5 * 5)
                buckets.setdefault(b, set()).add((row["dpid"], row["port_no"]))
                if last_t is not None and t - last_t > max_gap:
                    max_gap = t - last_t
                last_t = t if last_t is None or t > last_t else last_t
        lo, hi = int(marks["exp_start"].timestamp() // 5 * 5), int(marks["exp_end"].timestamp() // 5 * 5)
        want = max(1, (hi - lo) // 5)
        good = sum(1 for b in range(lo, hi, 5) if len(buckets.get(b, ())) >= 50)
        if good / want < 0.95:
            rep.add("ERROR", "port_coverage", "5 sn pencerelerin yalnızca %%%.0f'inde ≥50 port var (hedef ≥%%95)" % (100.0 * good / want))
        if max_gap > 12:
            rep.add("WARN", "port_gap", "ham port kaydında %.1f sn boşluk var" % max_gap)
    # olay günlüğü / telemetri
    ev = _read_jsonl(os.path.join(d, "events.jsonl"))
    if not ev:
        rep.add("ERROR" if (strict and typ == "FAILURE") else "WARN", "events_missing", "events.jsonl yok/boş (SDN_EVENT_LOG=1 ile controller başlatılmadı mı?)")
    elif typ == "FAILURE" and "suspend_before" in marks:
        downs = [e for e in ev if e["event"] == "LINK_DOWN" and e["t_epoch"] >= marks["suspend_before"].timestamp() - 1]
        ups = [e for e in ev if e["event"] == "LINK_UP" and "resume_before" in marks and e["t_epoch"] >= marks["resume_before"].timestamp() - 1]
        if not downs:
            rep.add("ERROR", "no_link_down", "suspend sonrası Controller LINK_DOWN kaydı yok: arıza etkili olmamış (yanlış node?)")
        else:
            rep.add("INFO", "down_lag_s", "LINK_DOWN gecikmesi (suspend_after'a göre): %.1f sn" % (downs[0]["t_epoch"] - marks["suspend_after"].timestamp()))
        if not ups:
            rep.add("ERROR", "no_link_up", "resume sonrası Controller LINK_UP kaydı yok")
        elif "resume_after" in marks:
            rep.add("INFO", "up_vs_resume_after_s", "LINK_UP, resume_after'a göre %+.1f sn" % (ups[0]["t_epoch"] - marks["resume_after"].timestamp()))
        ids = {e["experiment_id"] for e in ev}
        if ids and ids != {exp_id}:
            rep.add("WARN", "event_experiment_id", "olay günlüğündeki deney kimliği %s ≠ %s" % (sorted(ids), exp_id))
    lt = _read_jsonl(os.path.join(d, "link_telemetry.jsonl"))
    if not lt:
        rep.add("WARN", "link_telemetry_missing", "link_telemetry.jsonl yok (SDN_LINK_TELEMETRY=1)")
    # ---- v2: kimlik karışması, trafik/tc/topoloji metadata
    if meta.get("experiment_id") != exp_id:
        rep.add("ERROR", "id_mismatch", "meta.json kimliği %r ≠ klasör kimliği %r" % (meta.get("experiment_id"), exp_id))
    hint = id_type_hint(exp_id)
    if hint and hint != typ:
        rep.add("ERROR", "id_type_conflict", "kimlik %s ipucu veriyor ama tür %s" % (hint, typ))
    if os.path.exists(pcs):
        pids = set(_timeseries_info(pcs)["experiment_ids_in_rows"])
        if pids and pids != {exp_id}:
            rep.add("ERROR", "id_mixup_port_slice", "port dilimindeki deney kimlikleri %s ≠ %s (başka deneyin verisi karışmış)" % (sorted(pids), exp_id))
    for name, rows in (("events.jsonl", ev), ("link_telemetry.jsonl", lt)):
        ids = {r.get("experiment_id") for r in rows if r.get("experiment_id")}
        if ids and ids != {exp_id}:
            rep.add("ERROR", "id_mixup_" + name.split(".")[0], "%s içindeki deney kimlikleri %s ≠ %s" % (name, sorted(ids), exp_id))
    loud = "ERROR" if strict else "WARN"
    if typ in ("LOAD", "CONGESTION"):
        tp = os.path.join(d, "traffic.json")
        if not os.path.exists(tp):
            rep.add(loud, "traffic_missing", "traffic.json yok (traffic-record): üreteç/komut/hedef hız kayıtsız, karşılaştırılabilirlik denetlenemez")
        else:
            tj = _read_json(tp)
            if tj.get("experiment_id") != exp_id:
                rep.add("ERROR", "id_mixup_traffic", "traffic.json kimliği %r ≠ %r" % (tj.get("experiment_id"), exp_id))
            for f_ in ("generator", "command_client"):
                if not tj.get(f_):
                    rep.add(loud, "traffic_field_missing", "traffic.%s eksik" % f_)
            for f_ in ("target_mode", "bytes_received", "target_duration_s", "pair_id", "profile_id"):
                if tj.get(f_) in (None, ""):
                    rep.add("WARN", "traffic_field_missing", "traffic.%s eksik (uydurulmadı)" % f_)
            if tj.get("target_mode") == "rate_limited" and not tj.get("target_rate_mbps"):
                rep.add("ERROR", "traffic_target_inconsistent", "target_mode=rate_limited ama hedef hız yok")
            if tj.get("bytes_received") is None and _attachment(d, "receiver_bytes")[0] is None:
                rep.add(loud, "receiver_bytes_missing", "alınan bayt kaydı yok (traffic-record --bytes-received veya attach receiver_bytes)")
    if typ == "CONGESTION":
        tcj = os.path.join(d, "tc.json")
        ta, _x = _attachment(d, "tc_after")
        if not os.path.exists(tcj):
            rep.add(loud, "tc_declared_missing", "tc.json yok (tc-record): beyan edilen sınır kayıtsız")
        elif ta:
            decl, obs = _read_json(tcj)["declared_rate_kbit"], parse_tc(ta)["rate_kbit"]
            if obs is None:
                rep.add("WARN", "tc_rate_unparsed", "tc_after çıktısından hız sınırı okunamadı")
            elif abs(obs - decl) > 0.01 * decl:
                rep.add("ERROR", "tc_rate_mismatch", "beyan edilen sınır %g kbit ≠ tc çıktısındaki %g kbit" % (decl, obs))
        rs, _y = _attachment(d, "tc_restored")
        if not rs:
            rep.add("WARN", "tc_restored_missing", "tc_restored eki yok: kuralın kaldırıldığı kanıtsız")
        elif _restored_qdisc(rs)["tbf_present"]:
            rep.add("ERROR", "tc_not_restored", "tc_restored çıktısında tbf hâlâ var")
    sip = os.path.join(d, "slice_info.json")
    if os.path.exists(sip):
        for k_, v_ in _read_json(sip).items():
            fx = v_.get("rows_foreign_experiment_excluded") or v_.get("lines_foreign_experiment_excluded")
            if fx:
                rep.add("WARN", "foreign_rows_excluded", "%s: başka deney kimlikli %d satır dilime alınmadı (Controller yanlış kimlikle çalışmış olabilir)" % (k_, fx))
    if not os.path.exists(os.path.join(d, "record.json")):
        rep.add("WARN", "record_missing", "record.json yok (finalize/summarize): birleşik kayıt üretilmemiş")
    if not os.path.exists(os.path.join(d, "topology.json")):
        rep.add("WARN", "topology_missing", "topology.json yok (topology komutu): GNN/graf modelleri için bağlantı yapısı kayıtsız")
    # ---- bütünlük
    mf = os.path.join(d, "manifest.json")
    if not os.path.exists(mf):
        rep.add("WARN" if not strict else "ERROR", "not_finalized", "finalize edilmemiş: bütünlük kaydı yok")
    else:
        recorded = _read_json(mf)["files"]
        now = _manifest_files(d)
        for rel, info in recorded.items():
            if rel not in now:
                rep.add("ERROR", "file_removed", "manifest'te olup yok: %s" % rel)
            elif now[rel]["sha256"] != info["sha256"]:
                rep.add("ERROR", "file_modified", "finalize'dan sonra değişmiş: %s" % rel)
        for rel in now:
            if rel not in recorded:
                rep.add("WARN", "file_added", "finalize'dan sonra eklenmiş: %s" % rel)
    # başıboş dosyalar (kabuk değişkeni boş kalmışsa)
    pr = project_root or os.getcwd()
    stray = [f for f in os.listdir(pr) if re.match(r"^_(up|down|state_after|controller_events|ping)", f)] if os.path.isdir(pr) else []
    if stray:
        rep.add("WARN", "stray_files", "proje kökünde başıboş dosyalar (boş değişkenle oluşmuş olabilir): %s" % ", ".join(sorted(stray)))
    ok = not rep.errors()
    doc = {"experiment_id": exp_id, "type": typ, "ok": ok, "verified_utc": iso(now_utc()), "items": rep.items}
    _write_json(os.path.join(d, "verify_report.json"), doc)
    return doc


def plan_annotations(exp_id, margin=3.0, root=None):
    """dataset_labels.py uyumlu anotasyon önerisi. Aralıklar yalnızca KANITLANABİLİR sınırlardan türetilir:
    FAILURE: link kesin down = [suspend_after, resume_before] (ikisi de komut DÖNDÜKTEN/ÖNCESİNDEN kaydedilir).
    Zorunlu işaret yoksa ValueError (uydurma yok)."""
    d = exp_dir(exp_id, root)
    meta = load_meta(d)
    typ = meta["type"]
    marks = {m["event"]: parse_iso(m["t_utc"]) for m in _read_jsonl(os.path.join(d, "marks.jsonl")) if m["event"] != "note"}
    m = datetime.timedelta(seconds=margin)
    need = lambda *ks: [k for k in ks if k not in marks]
    if typ == "FAILURE":
        miss = need("suspend_after", "resume_before")
        a, b, label, ev, note = (None,) * 5
        if not miss:
            a, b, label, ev = marks["suspend_after"] + m, marks["resume_before"] - m, "FAILURE", "physical_link_down"
            note = "GNS3 manuel Suspend/Resume; link kesin down aralığı suspend_after=%s .. resume_before=%s; ±%gs pay" % (
                iso(marks["suspend_after"]), iso(marks["resume_before"]), margin)
    elif typ == "LOAD":
        miss = need("load_start", "load_end")
        if not miss:
            a, b, label, ev = marks["load_start"] + m, marks["load_end"] - m, "LOAD", "traffic_generator"
            note = "yük %s..%s; ±%gs pay" % (iso(marks["load_start"]), iso(marks["load_end"]), margin)
    elif typ == "CONGESTION":
        miss = need("load_start", "load_end", "tc_apply_after", "tc_clear_before")
        if not miss:
            a = max(marks["load_start"], marks["tc_apply_after"]) + m
            b = min(marks["load_end"], marks["tc_clear_before"]) - m
            label, ev = "CONGESTION", "drop_counters"
            note = "tc sınırı %s..%s ve yük birlikte; ±%gs pay; tc dropped kanıtı tc_after ekinde" % (
                iso(marks["tc_apply_after"]), iso(marks["tc_clear_before"]), margin)
    else:   # NORMAL
        miss = need("exp_start", "exp_end", "ping_start")
        if not miss:
            if any(f in marks for f in FORBIDDEN["NORMAL"]):
                raise ValueError("NORMAL deneyde eylem işareti var; taban çizgisi temiz değil")
            a, b, label, ev = marks["exp_start"] + m, marks["exp_end"] - m, "NORMAL", "baseline_no_fault"
            note = "arıza/yük/tc yok; yalnızca 1 pps ping probe; deney %s..%s" % (iso(marks["exp_start"]), iso(marks["exp_end"]))
    if miss:
        raise ValueError("eksik işaret(ler): %s -> anotasyon üretilemez" % ", ".join(miss))
    if b <= a:
        raise ValueError("aralık boş (pay çıkarıldıktan sonra bitiş<=başlangıç)")
    p = os.path.join(d, "annotations.csv")
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(("experiment_id", "start_utc", "end_utc", "label", "evidence_type", "evidence_note"))
        w.writerow((exp_id, iso(a), iso(b), label, ev, note))
    return p, (a, b, label)


def controller_env(exp_id, root=None):
    """Controller'ı bu deney için başlatırken kullanılacak SDN_* ortamı (YALNIZ BASAR; hiçbir şey çalıştırılmaz)."""
    exp_dir(exp_id, root)                                  # kimlik doğrulaması
    raw = os.path.join(root or root_dir(), "_raw")
    return [("SDN_DATASET", "1"), ("SDN_DATASET_EXPERIMENT", exp_id),
            ("SDN_DATASET_PATH", os.path.join(raw, exp_id + "_port.csv")),
            ("SDN_DATASET_STOP_FILE", "/tmp/%s.STOP" % exp_id),
            ("SDN_DATASET_SESSION", "1"),
            ("SDN_EVENT_LOG", "1"), ("SDN_EVENT_LOG_PATH", os.path.join(raw, exp_id + ".events.jsonl")),
            ("SDN_LINK_TELEMETRY", "1"), ("SDN_LINK_TELEMETRY_PATH", os.path.join(raw, exp_id + ".link_telemetry.jsonl"))]


def cmd_check_controller(expect_id=None, proc="/proc"):
    """Çalışan osken-manager süreçlerinin SDN_* ortamını OKUR (yalnızca /proc; sinyal göndermez)."""
    res = []
    for pid in sorted(p for p in os.listdir(proc) if p.isdigit()):
        try:
            with open(os.path.join(proc, pid, "cmdline"), "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode(errors="replace")
            if "osken-manager" not in cmd or "sdn_controller" not in cmd or "pgrep" in cmd or "bash -c" in cmd:
                continue
            with open(os.path.join(proc, pid, "environ"), "rb") as f:
                raw_env = f.read().decode(errors="replace")
            env = dict(kv.split("=", 1) for kv in raw_env.split("\0") if "=" in kv)
        except OSError:
            continue
        sdn = {k: v for k, v in env.items() if k.startswith("SDN_")}
        issues = []
        if expect_id and sdn.get("SDN_DATASET_EXPERIMENT") != expect_id:
            issues.append("SDN_DATASET_EXPERIMENT=%r ≠ beklenen %r" % (sdn.get("SDN_DATASET_EXPERIMENT"), expect_id))
        if sdn.get("SDN_DATASET") not in ("1", "true", "yes", "on"):
            issues.append("SDN_DATASET kapalı: port CSV üretilmiyor")
        if sdn.get("SDN_EVENT_LOG") not in ("1", "true", "yes", "on"):
            issues.append("SDN_EVENT_LOG kapalı: olay günlüğü yok")
        if sdn.get("SDN_LINK_TELEMETRY") not in ("1", "true", "yes", "on"):
            issues.append("SDN_LINK_TELEMETRY kapalı: bağlantı telemetrisi yok")
        if not (sdn.get("SDN_DATASET_STOP_FILE") or sdn.get("SDN_DATASET_MAX_SECONDS")):
            issues.append("durdurma denetimi yok (SDN_DATASET_STOP_FILE / SDN_DATASET_MAX_SECONDS): CSV süreç ölene dek büyür")
        res.append({"pid": int(pid), "sdn_env": sdn, "issues": issues})
    return res


# ---------------------------------------------------------------- v2: trafik / tc / topoloji / birleşik kayıt
# İlke: ölçülemeyen/bilinmeyen alan UYDURULMAZ; null + `missing` listesi + `basis` (operator|parsed|derived) ile işaretlenir.
TRAFFIC_FIELDS = ("generator", "protocol", "command_client", "command_server", "src_host", "dst_host", "dst_ip", "dst_port",
                  "target_mode", "target_rate_mbps", "target_duration_s", "bytes_sent", "bytes_received", "profile_id",
                  "pair_id", "pair_role")
TARGET_MODES = ("unbounded", "rate_limited")      # unbounded: hız sınırlanmadı (üreteç/yol belirler); rate_limited: hedef Mbps verildi


def _norm_cmd(c):
    return " ".join(str(c).split()) if c else None


def _first_int(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        m = re.search(r"\d+", f.read())
    return int(m.group(0)) if m else None


def _missing(doc, fields):
    return [k for k in fields if doc.get(k) in (None, "")]


def cmd_traffic_record(exp_id, generator=None, command_client=None, command_server=None, protocol=None, src_host=None,
                       dst_host=None, dst_ip=None, dst_port=None, target_rate_mbps=None, unbounded=False,
                       target_duration_s=None, bytes_sent=None, bytes_received=None, profile_id=None, pair_id=None,
                       pair_role=None, root=None):
    """traffic.json. İlk çağrı alanları yazar; sonraki çağrılar YALNIZ boş (null) alanları doldurur, dolu alanı
    değiştirmeye çalışırsa reddedilir. Komut metni olduğu gibi (tam) saklanır. LOAD/CONGESTION dışında anlamsız."""
    d = exp_dir(exp_id, root)
    meta = load_meta(d)
    if meta["type"] not in ("LOAD", "CONGESTION"):
        raise ValueError("traffic-record yalnız LOAD/CONGESTION deneyleri içindir (tür: %s)" % meta["type"])
    if target_rate_mbps is not None and unbounded:
        raise ValueError("--target-mbps ile --unbounded birlikte verilemez")
    if target_rate_mbps is not None and target_rate_mbps <= 0:
        raise ValueError("hedef hız > 0 olmalı")
    if command_client is not None and not str(command_client).strip():
        raise ValueError("komut metni boş olamaz")
    p = os.path.join(d, "traffic.json")
    doc = _read_json(p) if os.path.exists(p) else {"schema": 1, "experiment_id": exp_id, "type": meta["type"],
                                                    "first_recorded_utc": iso(now_utc()), "basis": {}}
    prm = meta.get("params", {})
    given = {"generator": generator, "protocol": protocol, "command_client": command_client, "command_server": command_server,
             "src_host": src_host, "dst_host": dst_host, "dst_ip": dst_ip, "dst_port": dst_port,
             "target_mode": "unbounded" if unbounded else ("rate_limited" if target_rate_mbps is not None else None),
             "target_rate_mbps": target_rate_mbps, "target_duration_s": target_duration_s, "bytes_sent": bytes_sent,
             "bytes_received": bytes_received, "profile_id": profile_id or prm.get("profile_id"),
             "pair_id": pair_id or prm.get("pair_id"), "pair_role": pair_role or prm.get("pair_role")}
    for k, v in given.items():
        if v is None:
            doc.setdefault(k, None)
            continue
        if doc.get(k) not in (None, "") and doc[k] != v:
            raise ValueError("%s zaten kayıtlı (%r) ve farklı değer verildi (%r): üzerine yazılmaz" % (k, doc[k], v))
        if doc.get(k) in (None, ""):
            doc[k] = v
            doc["basis"][k] = "operator"
    doc["updated_utc"] = iso(now_utc())
    doc["missing_fields"] = _missing(doc, TRAFFIC_FIELDS)
    _write_json(p, doc)
    return doc


def cmd_tc_record(exp_id, rate_kbit, command=None, qdisc=None, burst=None, latency_ms=None, interface=None, root=None):
    """tc.json: operatörün BEYAN ettiği sınır (summarize/verify, tc_after çıktısındaki gerçek kuralla karşılaştırır)."""
    d = exp_dir(exp_id, root)
    meta = load_meta(d)
    if meta["type"] != "CONGESTION":
        raise ValueError("tc-record yalnız CONGESTION deneyleri içindir")
    if rate_kbit is None or rate_kbit <= 0:
        raise ValueError("rate_kbit > 0 olmalı")
    p = os.path.join(d, "tc.json")
    if os.path.exists(p):
        raise ValueError("tc.json zaten var, üzerine yazılmaz")
    doc = {"schema": 1, "experiment_id": exp_id, "recorded_utc": iso(now_utc()), "declared_rate_kbit": rate_kbit,
           "qdisc": qdisc, "burst": burst, "latency_ms": latency_ms, "interface": interface,
           "command": command if command and str(command).strip() else None}
    doc["missing_fields"] = _missing(doc, ("qdisc", "burst", "latency_ms", "interface", "command"))
    _write_json(p, doc)
    return doc


def parse_tc(path):
    """tc -s qdisc çıktısı -> sınır (kbit), gönderilen bayt/paket, dropped, overlimits (tbf bloğundan).
    Hız birimleri: bit/Kbit/Mbit/Gbit. Bulunamayan alan None."""
    with open(path, encoding="utf-8", errors="replace") as f:
        t = f.read()
    out = {"qdisc": None, "rate_kbit": None, "sent_bytes": None, "sent_pkts": None, "dropped": None, "overlimits": None}
    m = re.search(r"qdisc tbf [^\n]*?rate (\d+(?:\.\d+)?)([KMG]?)bit", t)
    if m:
        out["qdisc"] = "tbf"
        out["rate_kbit"] = float(m.group(1)) * {"": 1e-3, "K": 1.0, "M": 1e3, "G": 1e6}[m.group(2)]
    b = re.search(r"qdisc tbf[^\n]*\n\s*Sent (\d+) bytes (\d+) pkt \(dropped (\d+), overlimits (\d+)", t)
    if b:
        out.update({"sent_bytes": int(b.group(1)), "sent_pkts": int(b.group(2)),
                    "dropped": int(b.group(3)), "overlimits": int(b.group(4))})
    return out


def _restored_qdisc(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        t = f.read()
    m = re.search(r"qdisc (\S+)", t)
    return {"qdisc": m.group(1) if m else None, "tbf_present": bool(re.search(r"qdisc tbf", t))}


def _attachment(d, kind):
    att = os.path.join(d, "attachments.json")
    for a in (_read_json(att) if os.path.exists(att) else []):
        if a["kind"] == kind:
            return os.path.join(d, a["file"]), a
    return None, None


def _marks(d):
    return {m["event"]: parse_iso(m["t_utc"]) for m in _read_jsonl(os.path.join(d, "marks.jsonl")) if m["event"] != "note"}


def _timeseries_info(path):
    """Port CSV dilimi: satır, port sayısı, zaman aralığı, örnekleme aralığı (medyan), en büyük boşluk, sütunlar, kimlikler."""
    ts, ports, ids, n = [], set(), set(), 0
    with open(path, newline="", encoding="utf-8") as f:
        rd = csv.DictReader(f)
        header = rd.fieldnames
        for r in rd:
            n += 1
            ts.append(parse_iso(r["timestamp_utc"]).timestamp())
            ports.add((r.get("dpid_hex"), r.get("port_no")))
            ids.add(r.get("experiment_id"))
    uniq = sorted(set(round(t, 0) for t in ts))
    gaps = sorted(b - a for a, b in zip(uniq, uniq[1:]))
    fm = lambda t: iso(datetime.datetime.fromtimestamp(t, datetime.timezone.utc))
    return {"rows": n, "ports": len(ports), "columns": header, "experiment_ids_in_rows": sorted(x for x in ids if x),
            "first_utc": fm(min(ts)) if ts else None, "last_utc": fm(max(ts)) if ts else None,
            "poll_interval_median_s": gaps[len(gaps) // 2] if gaps else None, "max_gap_s": max(gaps) if gaps else None}


def cmd_topology(exp_id, ovs_map=None, root=None):
    """topology.json: GAT/TCN için KAYIPSIZ topoloji: düğümler (dpid), bağlantılar (iki uç dpid+port), port envanteri
    (ISL/uç ayrımı), bağlantı değişim zaman çizelgesi. Kaynak: deney içi events.jsonl + port_metrics_slice.csv (ağa dokunmaz).
    ovs_map ({'8f46': 'OpenvSwitch-1'}) yalnızca operatör verirse kullanılır; verilmezse ad 'MISSING'."""
    d = exp_dir(exp_id, root)
    load_meta(d)
    ev = _read_jsonl(os.path.join(d, "events.jsonl"))
    pc = os.path.join(d, "port_metrics_slice.csv")
    if not ev and not os.path.exists(pc):
        raise ValueError("events.jsonl ve port_metrics_slice.csv yok (önce slice)")
    snaps = [e for e in ev if e.get("event") == "TOPOLOGY_SNAPSHOT"]
    best = max(snaps, key=lambda e: ((e["detail"].get("link_count") or 0), e["t_epoch"])) if snaps else None
    nodes, links = {}, []
    if best:
        for sw in best["detail"].get("switches", []):
            nodes[sw] = {"dpid": sw, "short": sw[-4:]}
        for l in best["detail"].get("links", []):
            links.append({"a": {"dpid": l["src_dpid"], "port": l["src_port"]}, "b": {"dpid": l["dst_dpid"], "port": l["dst_port"]}})
    ports = {}
    if os.path.exists(pc):
        with open(pc, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                k = (r["dpid_hex"], int(r["port_no"]))
                e = ports.setdefault(k, {"dpid": r["dpid_hex"], "port_no": int(r["port_no"]), "port_name": r.get("port_name"),
                                         "isl_flag_values": set()})
                if r.get("isl_port") not in (None, ""):
                    e["isl_flag_values"].add(r["isl_port"])
                nodes.setdefault(r["dpid_hex"], {"dpid": r["dpid_hex"], "short": r["dpid_hex"][-4:]})
    plist = []
    for k in sorted(ports):
        e = ports[k]
        e["role"] = "isl" if e["isl_flag_values"] else "edge_or_unused"     # isl_port sütunu yalnız ISL portlarda dolu
        e["isl_flag_values"] = sorted(e["isl_flag_values"])
        plist.append(e)
    timeline = [{"t_utc": e["t_utc"], "event": e["event"], "link": "%s:%s<->%s:%s" % (
        e.get("src_dpid"), e.get("src_port"), e.get("dst_dpid"), e.get("dst_port"))} for e in ev
        if e.get("event") in ("TOPO_LINK_ADDED", "TOPO_LINK_REMOVED", "LINK_DOWN", "LINK_UP", "LINK_FAILURE")]
    for n in nodes.values():
        n["ovs_name"] = (ovs_map or {}).get(n["short"]) or "MISSING"
    static_match = None
    sp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ml", "topology_v4.json")
    if os.path.exists(sp) and links:
        st = {frozenset((tuple(x) for x in l)) for l in _read_json(sp)["links"]}
        cur = {frozenset(((l["a"]["dpid"][-4:], l["a"]["port"]), (l["b"]["dpid"][-4:], l["b"]["port"]))) for l in links}
        static_match = (st == cur)
    doc = {"schema": 1, "experiment_id": exp_id, "built_utc": iso(now_utc()), "source": ["events.jsonl", "port_metrics_slice.csv"],
           "snapshot_utc": best["t_utc"] if best else None, "nodes": [nodes[k] for k in sorted(nodes)], "links": links,
           "ports": plist, "link_timeline": timeline, "matches_static_ml_topology_v4": static_match,
           "missing": ([] if best else ["TOPOLOGY_SNAPSHOT yok (events.jsonl yok/boş): bağlantı listesi çıkarılamadı"]) +
                      [("ovs_name:%s" % n["short"]) for n in nodes.values() if n["ovs_name"] == "MISSING"]}
    _write_json(os.path.join(d, "topology.json"), doc)
    return doc


def cmd_summarize(exp_id, root=None):
    """record.json: tek, birleşik, makine-okunur deney kaydı. Eksikler `missing` listesine yazılır (uydurma yok)."""
    d = exp_dir(exp_id, root)
    meta = load_meta(d)
    typ = meta["type"]
    marks = _marks(d)
    miss = []
    timing = {}
    for k in REQUIRED[typ]:
        timing[k] = iso(marks[k]) if k in marks else None
        if k not in marks:
            miss.append("mark:%s" % k)
    dur = lambda a, b: (marks[b] - marks[a]).total_seconds() if a in marks and b in marks else None
    rec = {"schema": RECORD_SCHEMA, "experiment_id": exp_id, "type": typ, "built_utc": iso(now_utc()),
           "created_utc": meta.get("created_utc"), "host": meta.get("host"), "git_commit": meta.get("git_commit"),
           "ntp_synchronized": meta.get("ntp_synchronized"), "params": meta.get("params", {}),
           "start_utc": timing.get("exp_start"), "end_utc": timing.get("exp_end"), "duration_s": dur("exp_start", "exp_end"),
           "marks": timing}
    # ---- trafik
    tp = os.path.join(d, "traffic.json")
    if typ in ("LOAD", "CONGESTION"):
        if not os.path.exists(tp):
            miss.append("traffic.json (traffic-record çalıştırılmadı)")
            tr = {k: None for k in TRAFFIC_FIELDS}
        else:
            tr = _read_json(tp)
        rb, _a = _attachment(d, "receiver_bytes")
        recv, basis = tr.get("bytes_received"), "traffic.json"
        if recv is None and rb:
            recv, basis = _first_int(rb), "receiver_bytes eki"
            tr["bytes_received"] = recv
            tr.setdefault("basis", {})["bytes_received"] = "parsed:receiver_bytes"
        tr["missing_fields"] = _missing(tr, TRAFFIC_FIELDS)
        miss += ["traffic.%s" % k for k in tr["missing_fields"]]
        load_dur = dur("load_start", "load_end")
        tr["load_duration_s"] = load_dur
        tr["achieved_rate_mbps"] = round(recv * 8 / load_dur / 1e6, 4) if recv is not None and load_dur else None
        tr["achieved_rate_basis"] = ("bytes_received(%s) / (load_end - load_start) işaretleri" % basis) if tr["achieved_rate_mbps"] is not None else None
        tr["achieved_to_target_ratio"] = (round(tr["achieved_rate_mbps"] / tr["target_rate_mbps"], 3)
                                          if tr["achieved_rate_mbps"] is not None and tr.get("target_rate_mbps") else None)
        tr["sender_receiver_bytes_ratio"] = (round(tr["bytes_sent"] / recv, 4) if tr.get("bytes_sent") and recv else None)
        if tr["achieved_rate_mbps"] is None:
            miss.append("traffic.achieved_rate_mbps (alınan bayt veya load işaretleri eksik)")
        rec["traffic"] = tr
    # ---- tc
    if typ == "CONGESTION":
        tcj = os.path.join(d, "tc.json")
        decl = _read_json(tcj) if os.path.exists(tcj) else None
        if decl is None:
            miss.append("tc.json (tc-record çalıştırılmadı): beyan edilen sınır yok")
        else:
            miss += ["tc.%s" % k for k in decl.get("missing_fields", [])]
        ta, _x = _attachment(d, "tc_after")
        tr_, _y = _attachment(d, "tc_restored")
        tcs = parse_tc(ta) if ta else None
        if not ta:
            miss.append("attachment:tc_after")
        if not tr_:
            miss.append("attachment:tc_restored")
        g = lambda k: iso(marks[k]) if k in marks else None
        tcd = {"declared": decl, "observed_after": tcs, "restored": _restored_qdisc(tr_) if tr_ else None,
               "apply_before_utc": g("tc_apply_before"), "apply_after_utc": g("tc_apply_after"),
               "clear_before_utc": g("tc_clear_before"), "clear_after_utc": g("tc_clear_after"),
               "effective_window_s": dur("tc_apply_after", "tc_clear_before"),
               "dropped_packets": tcs["dropped"] if tcs else None,
               "limit_mbps_effective": round(tcs["rate_kbit"] / 1000.0, 4) if tcs and tcs["rate_kbit"] else None}
        ach = rec.get("traffic", {}).get("achieved_rate_mbps")
        tcd["achieved_to_limit_ratio"] = round(ach / tcd["limit_mbps_effective"], 3) if ach is not None and tcd["limit_mbps_effective"] else None
        rec["tc"] = tcd
    # ---- ping
    ps = os.path.join(d, "ping_summary.json")
    if os.path.exists(ps):
        rec["ping"] = _read_json(ps)
        pj = _read_jsonl(os.path.join(d, "ping.jsonl"))
        a, b = (marks.get("load_start"), marks.get("load_end")) if typ in ("LOAD", "CONGESTION") else (None, None)
        if typ == "CONGESTION" and "tc_apply_after" in marks and "tc_clear_before" in marks:
            a, b = marks["tc_apply_after"], marks["tc_clear_before"]
        if a and b:
            phases = {}
            for name, sel in (("before", lambda t: t < a), ("during", lambda t: a <= t < b), ("after", lambda t: t >= b)):
                v = sorted(r["rtt_ms"] for r in pj if not r["lost"] and r["t_utc"] and sel(parse_iso(r["t_utc"])))
                phases[name] = {"n": len(v), "median_ms": v[len(v) // 2] if v else None, "max_ms": v[-1] if v else None}
            rec["ping_rtt_by_phase"] = phases
    else:
        miss.append("ping_summary.json (ping-ingest)")
    # ---- dosya konumları, zaman serisi, olaylar, topoloji
    files = {}
    for key, name in (("port_slice", "port_metrics_slice.csv"), ("events", "events.jsonl"), ("link_telemetry", "link_telemetry.jsonl"),
                      ("topology", "topology.json"), ("ping", "ping.jsonl")):
        pth = os.path.join(d, name)
        files[key] = ({"path": os.path.relpath(pth, d), "bytes": os.path.getsize(pth), "sha256": sha256_file(pth)}
                      if os.path.exists(pth) else None)
        if files[key] is None:
            miss.append("file:%s" % name)
    sp = os.path.join(d, "slice_info.json")
    sl = _read_json(sp) if os.path.exists(sp) else {}
    files["raw_sources"] = {k: v.get("source") for k, v in sl.items() if isinstance(v, dict)}
    files["controller_expected_raw_paths"] = {k.replace("SDN_", "").lower(): v for k, v in controller_env(exp_id, root) if k.endswith("_PATH")}
    rec["files"] = files
    pc = os.path.join(d, "port_metrics_slice.csv")
    rec["time_series"] = _timeseries_info(pc) if os.path.exists(pc) else None
    lt = _read_jsonl(os.path.join(d, "link_telemetry.jsonl"))
    rec["link_telemetry"] = ({"records": len(lt), "link_ids": sorted({x.get("link_id") for x in lt if x.get("link_id")}),
                              "experiment_ids": sorted({x.get("experiment_id") for x in lt if x.get("experiment_id")})} if lt else None)
    evs = _read_jsonl(os.path.join(d, "events.jsonl"))
    rec["events"] = ({"records": len(evs), "types": {k: sum(1 for e in evs if e["event"] == k) for k in sorted({e["event"] for e in evs})},
                      "experiment_ids": sorted({e.get("experiment_id") for e in evs if e.get("experiment_id")})} if evs else None)
    tpj = os.path.join(d, "topology.json")
    if os.path.exists(tpj):
        tj = _read_json(tpj)
        rec["topology_summary"] = {"nodes": len(tj["nodes"]), "links": len(tj["links"]), "matches_static": tj["matches_static_ml_topology_v4"],
                                   "missing": tj["missing"]}
        miss += ["topology:%s" % m for m in tj["missing"]]
    else:
        rec["topology_summary"] = None
    rec["missing"] = sorted(set(miss))
    _write_json(os.path.join(d, "record.json"), rec)
    return rec


def _pair_checks(a, b, tol_rel=GEN_TOL_REL):
    """İki kayıt (LOAD, CONGESTION) için karşılaştırılabilirlik denetimleri: [(ad, PASS|FAIL|UNKNOWN, ayrıntı)]."""
    out = []
    ta, tb = a.get("traffic") or {}, b.get("traffic") or {}

    def eq(name, key, norm=lambda x: x):
        va, vb = ta.get(key), tb.get(key)
        if va in (None, "") or vb in (None, ""):
            out.append((name, "UNKNOWN", "kayıt eksik: LOAD=%r, CONGESTION=%r" % (va, vb)))
        else:
            out.append((name, "PASS" if norm(va) == norm(vb) else "FAIL", "LOAD=%r, CONGESTION=%r" % (va, vb)))
    eq("aynı_üreteç", "generator", lambda x: str(x).lower())
    eq("aynı_istemci_komutu", "command_client", _norm_cmd)
    eq("aynı_sunucu_komutu", "command_server", _norm_cmd)
    eq("aynı_protokol", "protocol", lambda x: str(x).upper())
    eq("aynı_kaynak_host", "src_host")
    eq("aynı_hedef_host", "dst_host")
    eq("aynı_hedef_ip", "dst_ip")
    eq("aynı_hedef_port", "dst_port")
    eq("aynı_hedef_hız_modu", "target_mode")
    eq("aynı_hedef_hız", "target_rate_mbps")
    eq("aynı_profil", "profile_id")
    eq("aynı_çift_kimliği", "pair_id")
    da, db = ta.get("target_duration_s"), tb.get("target_duration_s")
    out.append(("hedef_süre_yakın", "UNKNOWN" if da is None or db is None else
                ("PASS" if abs(da - db) <= max(MIN_COMPARE_TARGET_TOL_S, 0.1 * da) else "FAIL"), "LOAD=%r s, CONGESTION=%r s" % (da, db)))
    la, lb = ta.get("load_duration_s"), tb.get("load_duration_s")
    out.append(("ölçülen_yük_süresi_yakın", "UNKNOWN" if la is None or lb is None else
                ("PASS" if abs(la - lb) <= max(MIN_COMPARE_TARGET_TOL_S, 0.1 * la) else "FAIL"), "LOAD=%s s, CONGESTION=%s s" % (la, lb)))
    ga, gb = a.get("git_commit"), b.get("git_commit")
    out.append(("aynı_git_commit", "UNKNOWN" if not ga or not gb else ("PASS" if ga == gb else "FAIL"), "%s / %s" % (ga, gb)))
    sa, sb = a.get("topology_summary"), b.get("topology_summary")
    out.append(("topoloji_statik_ile_aynı", "UNKNOWN" if not sa or not sb or sa["matches_static"] is None or sb["matches_static"] is None
                else ("PASS" if sa["matches_static"] and sb["matches_static"] else "FAIL"),
                "%s / %s" % (sa and sa["matches_static"], sb and sb["matches_static"])))
    pa, pb = (a.get("ping") or {}), (b.get("ping") or {})
    out.append(("aynı_ping_aralığı", "UNKNOWN" if not pa or not pb else
                ("PASS" if pa.get("interval_assumed_s") == pb.get("interval_assumed_s") else "FAIL"),
                "%s / %s" % (pa.get("interval_assumed_s"), pb.get("interval_assumed_s"))))
    ach_a = ta.get("achieved_rate_mbps")
    ra = ta.get("achieved_to_target_ratio")
    out.append(("load_hedefe_ulaştı", "UNKNOWN" if ra is None else ("PASS" if abs(ra - 1) <= tol_rel else "FAIL"),
                "gerçek/hedef=%s (tolerans ±%g)" % (ra, tol_rel)))
    tc = b.get("tc") or {}
    lim = tc.get("limit_mbps_effective")
    out.append(("tc_sınırı_yükten_küçük", "UNKNOWN" if lim is None or ach_a is None else ("PASS" if lim < ach_a else "FAIL"),
                "tc sınırı=%s Mbps, LOAD gerçek hızı=%s Mbps (sınır yükü kısıtlamalı)" % (lim, ach_a)))
    r = tc.get("achieved_to_limit_ratio")
    out.append(("cong_hız_sınırda", "UNKNOWN" if r is None else ("PASS" if r <= TC_TOL_REL else "FAIL"), "gerçek/sınır=%s" % r))
    dr = tc.get("dropped_packets")
    out.append(("cong_paket_düşmesi_var", "UNKNOWN" if dr is None else ("PASS" if dr > 0 else "FAIL"), "dropped=%s" % dr))
    rs = tc.get("restored") or {}
    out.append(("tc_geri_alındı", "UNKNOWN" if not rs else ("PASS" if not rs.get("tbf_present") else "FAIL"), str(rs)))
    lp = (a.get("ping") or {}).get("loss_pct")
    out.append(("load_ping_kaybı_yok", "UNKNOWN" if lp is None else ("PASS" if lp == 0 else "FAIL"), "loss=%s" % lp))
    return out


def cmd_compare(id_a, id_b, root=None):
    """LOAD ↔ CONGESTION karşılaştırılabilirlik denetimi (record.json'lardan). Çıktı <root>/_pairs/<A>__<B>.json.
    Hüküm: COMPARABLE (hepsi PASS) | NOT_COMPARABLE (en az bir FAIL) | UNVERIFIABLE (FAIL yok ama UNKNOWN var)."""
    docs = {}
    for i in (id_a, id_b):
        p = os.path.join(exp_dir(i, root), "record.json")
        if not os.path.exists(p):
            raise ValueError("record.json yok (önce summarize/finalize): %s" % i)
        docs[i] = _read_json(p)
    a, b = docs[id_a], docs[id_b]
    if (a["type"], b["type"]) != ("LOAD", "CONGESTION"):
        raise ValueError("ilk kimlik LOAD, ikincisi CONGESTION olmalı (verilen: %s, %s)" % (a["type"], b["type"]))
    checks = _pair_checks(a, b)
    st = [c[1] for c in checks]
    verdict = "NOT_COMPARABLE" if "FAIL" in st else ("UNVERIFIABLE" if "UNKNOWN" in st else "COMPARABLE")
    res = {"load": id_a, "congestion": id_b, "verdict": verdict,
           "checks": [{"check": c[0], "status": c[1], "detail": c[2]} for c in checks], "built_utc": iso(now_utc())}
    base = os.path.join(root or root_dir(), "_pairs")
    os.makedirs(base, exist_ok=True)
    _write_json(os.path.join(base, "%s__%s.json" % (id_a, id_b)), res)
    return res


# ---------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(prog="experiment_record", description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=None, help="deney kökü (varsayılan datasets/manual_runs veya SDN_EXPERIMENT_ROOT)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("id"); p.add_argument("--type", required=True, choices=TYPES)
    p.add_argument("--param", action="append", default=[], metavar="K=V")
    p.add_argument("--profile", help="trafik profili kimliği (LOAD/CONG çifti için ortak)")
    p.add_argument("--pair", help="karşılaştırmalı çift kimliği (LOAD ve CONG için aynı)")
    p.add_argument("--role", choices=("load", "congestion"), help="çift içindeki rol")
    p = sub.add_parser("mark"); p.add_argument("id"); p.add_argument("event"); p.add_argument("--note"); p.add_argument("--at")
    p = sub.add_parser("attach"); p.add_argument("id"); p.add_argument("--kind", required=True); p.add_argument("file")
    p = sub.add_parser("ping-ingest"); p.add_argument("id"); p.add_argument("file"); p.add_argument("--interval", type=float, default=1.0)
    p = sub.add_parser("slice"); p.add_argument("id"); p.add_argument("--port-csv"); p.add_argument("--events")
    p.add_argument("--link-telemetry"); p.add_argument("--pad", type=float, default=60)
    p = sub.add_parser("finalize"); p.add_argument("id")
    p = sub.add_parser("verify"); p.add_argument("id"); p.add_argument("--strict", action="store_true")
    p = sub.add_parser("plan-annotations"); p.add_argument("id"); p.add_argument("--margin", type=float, default=3.0)
    p = sub.add_parser("controller-env"); p.add_argument("id")
    p = sub.add_parser("check-controller"); p.add_argument("--expect-id")
    p = sub.add_parser("status"); p.add_argument("id")
    p = sub.add_parser("traffic-record", help="trafik üreticisi/komutu/hedef hız/bayt (LOAD,CONGESTION)"); p.add_argument("id")
    for o_ in ("generator", "protocol", "src-host", "dst-host", "dst-ip", "profile-id", "pair-id", "pair-role"):
        p.add_argument("--" + o_)
    p.add_argument("--command-client", help="istemci komutunun TAM metni"); p.add_argument("--command-server")
    p.add_argument("--dst-port", type=int); p.add_argument("--target-mbps", type=float)
    p.add_argument("--unbounded", action="store_true", help="hız sınırlanmadı (hedef hız yok)")
    p.add_argument("--target-duration-s", type=float); p.add_argument("--bytes-sent", type=int); p.add_argument("--bytes-received", type=int)
    p = sub.add_parser("tc-record", help="beyan edilen tc sınırı (CONGESTION)"); p.add_argument("id")
    p.add_argument("--rate-kbit", type=float, required=True); p.add_argument("--command"); p.add_argument("--qdisc")
    p.add_argument("--burst"); p.add_argument("--latency-ms", type=float); p.add_argument("--interface")
    p = sub.add_parser("topology", help="events+port diliminden topology.json"); p.add_argument("id")
    p.add_argument("--ovs-map", action="append", default=[], metavar="8f46=OpenvSwitch-1")
    p = sub.add_parser("summarize", help="birleşik record.json"); p.add_argument("id")
    p = sub.add_parser("missing", help="eksik metadata listesi"); p.add_argument("id")
    p = sub.add_parser("compare", help="LOAD<->CONGESTION karşılaştırılabilirlik"); p.add_argument("load_id"); p.add_argument("cong_id")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "init":
            params = dict(kv.split("=", 1) for kv in a.param)
            for k_, v_ in (("profile_id", a.profile), ("pair_id", a.pair), ("pair_role", a.role)):
                if v_:
                    params[k_] = v_
            d, _ = cmd_init(a.id, a.type, params, a.root)
            print("OLUŞTURULDU %s\nController'ı SDN_DATASET_EXPERIMENT=%s ile başlattığınızdan emin olun." % (d, a.id))
        elif a.cmd == "mark":
            rec, warn = cmd_mark(a.id, a.event, a.note, a.at, a.root)
            print("%s %s" % (rec["t_utc"], rec["event"]))
            for w in warn:
                print("UYARI:", w, file=sys.stderr)
        elif a.cmd == "attach":
            print("EKLENDİ", cmd_attach(a.id, a.kind, a.file, a.root))
        elif a.cmd == "ping-ingest":
            print(json.dumps(cmd_ping_ingest(a.id, a.file, a.interval, a.root), ensure_ascii=False))
        elif a.cmd == "slice":
            print(json.dumps(cmd_slice(a.id, a.port_csv, a.events, a.link_telemetry, a.pad, a.root), ensure_ascii=False, indent=1))
        elif a.cmd == "finalize":
            doc = cmd_finalize(a.id, a.root)
            print("MANİFEST %d dosya" % len(doc["files"]))
        elif a.cmd == "verify":
            doc = verify(a.id, a.strict, a.root)
            for i in doc["items"]:
                print("%-5s %-22s %s" % (i["level"], i["code"], i["msg"]))
            print("SONUÇ:", "GEÇERLİ" if doc["ok"] else "GEÇERSİZ (hata var)")
            return 0 if doc["ok"] else 1
        elif a.cmd == "plan-annotations":
            p_, (s, e, l) = plan_annotations(a.id, a.margin, a.root)
            print("YAZILDI %s  %s  %s -> %s" % (p_, l, iso(s), iso(e)))
        elif a.cmd == "controller-env":
            for k, v in controller_env(a.id, a.root):
                print("export %s=%s" % (k, v))
        elif a.cmd == "check-controller":
            res = cmd_check_controller(a.expect_id)
            if not res:
                print("çalışan osken-manager süreci yok")
            for r in res:
                print("PID %d  %s" % (r["pid"], json.dumps(r["sdn_env"])))
                for i in r["issues"]:
                    print("  UYARI:", i)
            return 1 if any(r["issues"] for r in res) else 0
        elif a.cmd == "traffic-record":
            doc = cmd_traffic_record(a.id, a.generator, a.command_client, a.command_server, a.protocol, a.src_host, a.dst_host,
                                     a.dst_ip, a.dst_port, a.target_mbps, a.unbounded, a.target_duration_s, a.bytes_sent,
                                     a.bytes_received, a.profile_id, a.pair_id, a.pair_role, a.root)
            print("KAYDEDİLDİ traffic.json; EKSİK alanlar:", ", ".join(doc["missing_fields"]) or "yok")
        elif a.cmd == "tc-record":
            doc = cmd_tc_record(a.id, a.rate_kbit, a.command, a.qdisc, a.burst, a.latency_ms, a.interface, a.root)
            print("KAYDEDİLDİ tc.json; EKSİK alanlar:", ", ".join(doc["missing_fields"]) or "yok")
        elif a.cmd == "topology":
            om = dict(kv.split("=", 1) for kv in a.ovs_map)
            doc = cmd_topology(a.id, om, a.root)
            print("topology.json: %d düğüm, %d bağlantı, %d port; statik topolojiyle uyum=%s; eksik: %s" % (
                len(doc["nodes"]), len(doc["links"]), len(doc["ports"]), doc["matches_static_ml_topology_v4"], doc["missing"] or "yok"))
        elif a.cmd in ("summarize", "missing"):
            rec = cmd_summarize(a.id, a.root)
            if a.cmd == "summarize":
                print("record.json yazıldı; eksik %d alan" % len(rec["missing"]))
            for m_ in rec["missing"]:
                print("EKSİK:", m_)
            return 0 if a.cmd == "summarize" else (1 if rec["missing"] else 0)
        elif a.cmd == "compare":
            res = cmd_compare(a.load_id, a.cong_id, a.root)
            for c in res["checks"]:
                print("%-8s %-28s %s" % (c["status"], c["check"], c["detail"]))
            print("HÜKÜM:", res["verdict"])
            return 0 if res["verdict"] == "COMPARABLE" else 1
        elif a.cmd == "status":
            d = exp_dir(a.id, a.root)
            meta = load_meta(d)
            marks = _read_jsonl(os.path.join(d, "marks.jsonl"))
            have = {m["event"] for m in marks}
            print("%s [%s]" % (a.id, meta["type"]))
            for r in REQUIRED[meta["type"]]:
                print("  %-18s %s" % (r, next((m["t_utc"] for m in marks if m["event"] == r), "-- EKSİK --")))
    except (ValueError, OSError, KeyError) as e:
        print("HATA: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
