"""
Smart SDN (GNS3) - Aşama 9.8: uçtan uca ping ölçümlerini port verisiyle
zaman aralığına göre güvenli eşleştirme

Girdi (ikisi de SALT OKUNUR):
  * port veri seti CSV'si (DatasetCollector / stage9_birlesik_etiketli.csv)
  * utils/e2e_ping_collector.py'nin ürettiği ping CSV'si (bir veya daha çok)
Çıktı: YENİ bir CSV. Var olan dosyanın üzerine yazmayı REDDEDER; girdiyle
aynı yola yazmayı REDDEDER.

Eşleştirme kuralı
  Port satırı zamanı T ve interval_sec=I ise sayaç penceresi [T-I, T) olur.
  Pencereye t_sent_utc değeri düşen ping denemeleri aday olur. Pencere
  yalnızca AŞAĞIDAKİLERİN HEPSİ sağlanırsa "güvenilir" sayılır; biri
  sağlanmazsa latency_ms ve e2e_loss_percent BOŞ kalır (tahmin/interpolasyon
  YOK):
    * ping deneyi aynı experiment_id'ye sahip (aksi: no_experiment)
    * interval_sec geçerli ve pozitif                (bad_interval)
    * en az min_probes geçerli (reply/loss) deneme   (too_few_probes)
    * pencere kenarları dahil hiçbir boşluk max_gap_sec'ten büyük değil
      (ping verisi pencereyi kapsıyor)               (coverage_gap)
    * pencerede ölçüm hatası (status=error) yok      (probe_error)
    * pencereye tek bir ping çalışması (run_id) katkı veriyor
                                                     (multiple_runs)
    * hücre zaten doluysa üzerine yazılmaz           (existing_value)
  Değerler:
    latency_ms        penceredeki YANITLARIN ortalama RTT'si; hiç yanıt yoksa boş
    e2e_loss_percent  loss / (reply + loss) * 100
  Ek sütunlar (Aşama 10'da kalite süzgeci için): e2e_probes (kullanılan geçerli
  deneme sayısı) ve e2e_match (matched veya yukarıdaki neden kodu).

Notlar
  * Uçtan uca değer YOLUN özelliğidir, port özelliği değil: aynı örnekleme
    turundaki tüm portlar aynı değeri alır.
  * Çözünürlük deneme sayısıyla sınırlıdır (5 denemede %20 adım). e2e_probes'a
    bakın.
  * declared_load_mbps ve diğer tüm sütunlar OLDUĞU GİBİ aktarılır; bu modül
    onları üretmez/değiştirmez. declared_load_mbps ölçüm değil, operatörün
    bildirdiği yüktür.
  * Zaman damgaları aynı makinenin/saatin ürünü olmalıdır (controller ve ping
    toplayıcı aynı VM'de çalışmalı). Pencere ±1 sn (ping zaman aşımı) belirsizdir.

Kullanım:
    python3 -m utils.e2e_matcher PORT.csv PING.csv [PING2.csv ...] -o CIKTI.csv
"""

import argparse
import bisect
import collections
import csv
import datetime
import os
import sys

from utils import dataset_collector as dc
from utils import e2e_ping_collector as pc
from utils.dataset_labels import parse_utc

EXTRA_COLUMNS = ("e2e_probes", "e2e_match")
OUT_COLUMNS = tuple(dc.COLUMNS) + EXTRA_COLUMNS

DEFAULT_MIN_PROBES = 3
DEFAULT_MAX_GAP_SEC = 2.5

MATCHED = "matched"
NO_EXPERIMENT = "no_experiment"
BAD_INTERVAL = "bad_interval"
BAD_TIMESTAMP = "bad_timestamp"
TOO_FEW = "too_few_probes"
COVERAGE_GAP = "coverage_gap"
PROBE_ERROR = "probe_error"
MULTIPLE_RUNS = "multiple_runs"
EXISTING = "existing_value"


class Probe(object):
    __slots__ = ("t", "status", "rtt", "run_id")

    def __init__(self, t, status, rtt, run_id):
        self.t, self.status, self.rtt, self.run_id = t, status, rtt, run_id


class ProbeIndex(object):
    """experiment_id -> zamana göre sıralı denemeler."""

    def __init__(self):
        self._by_exp = collections.defaultdict(list)
        self._times = {}
        self.rows_loaded = 0
        self.rows_rejected = 0
        self.duplicates = 0
        self._seen = set()

    def load(self, path):
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if list(reader.fieldnames or []) != list(pc.COLUMNS):
                raise ValueError("%s: ping CSV başlığı beklenenle uyuşmuyor"
                                 % path)
            for row in reader:
                self._add(row)
        self._times = {}

    def _add(self, row):
        try:
            status = row["status"]
            if status not in pc.STATUSES:
                raise ValueError("durum")
            t = parse_utc(row["t_sent_utc"])
            rtt = None
            if status == pc.REPLY:
                rtt = float(row["rtt_ms"])
                if not (rtt >= 0) or rtt == float("inf"):
                    raise ValueError("rtt")
            elif row["rtt_ms"] not in ("", None):
                raise ValueError("yanıt dışı satırda rtt")
            exp, run = row["experiment_id"], row["run_id"]
            if not exp or not run:
                raise ValueError("kimlik")
            key = (run, row["probe_seq"])
        except (ValueError, KeyError, TypeError):
            self.rows_rejected += 1
            return
        if key in self._seen:
            self.duplicates += 1
            return
        self._seen.add(key)
        self._by_exp[exp].append(Probe(t, status, rtt, run))
        self.rows_loaded += 1

    def window(self, experiment_id, start, end):
        """[start, end) içindeki denemeler (t sırasıyla)."""
        probes = self._by_exp.get(experiment_id)
        if not probes:
            return None
        if experiment_id not in self._times:
            probes.sort(key=lambda p: p.t)
            self._times[experiment_id] = [p.t for p in probes]
        times = self._times[experiment_id]
        lo = bisect.bisect_left(times, start)
        hi = bisect.bisect_left(times, end)
        return probes[lo:hi]


def evaluate_window(probes, start, end, min_probes, max_gap_sec):
    """-> (neden, latency_ms, loss_percent, geçerli_deneme_sayısı).

    neden MATCHED değilse değerler None'dır."""
    if not probes:
        return TOO_FEW, None, None, 0
    if any(p.status == pc.ERROR for p in probes):
        return PROBE_ERROR, None, None, 0
    if len({p.run_id for p in probes}) > 1:
        return MULTIPLE_RUNS, None, None, 0
    n = len(probes)
    if n < min_probes:
        return TOO_FEW, None, None, n
    gap = datetime.timedelta(seconds=max_gap_sec)
    edges = [start] + [p.t for p in probes] + [end]
    if any(b - a > gap for a, b in zip(edges, edges[1:])):
        return COVERAGE_GAP, None, None, n
    rtts = [p.rtt for p in probes if p.status == pc.REPLY]
    loss = n - len(rtts)
    latency = (sum(rtts) / len(rtts)) if rtts else None
    return MATCHED, latency, 100.0 * loss / n, n


def match_files(port_csv, ping_csvs, output, min_probes=DEFAULT_MIN_PROBES,
                max_gap_sec=DEFAULT_MAX_GAP_SEC):
    """Eşleştirir; özet sözlüğü döner. Girdi dosyalarına dokunmaz."""
    if os.path.exists(output):
        raise ValueError("çıktı zaten var, üzerine yazılmaz: %s" % output)
    for p in [port_csv] + list(ping_csvs):
        if os.path.abspath(p) == os.path.abspath(output):
            raise ValueError("çıktı yolu girdiyle aynı olamaz: %s" % p)
    index = ProbeIndex()
    for p in ping_csvs:
        index.load(p)

    reasons = collections.Counter()
    by_exp = collections.defaultdict(collections.Counter)
    total = 0
    directory = os.path.dirname(output)
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp = output + ".partial"
    try:
        with open(port_csv, newline="", encoding="utf-8") as fin, \
                open(tmp, "w", newline="", encoding="utf-8") as fout:
            reader = csv.DictReader(fin)
            missing = [c for c in dc.COLUMNS if c not in (reader.fieldnames
                                                          or [])]
            if missing:
                raise ValueError("port CSV'de eksik sütun: %s" % missing)
            writer = csv.writer(fout, lineterminator="\n")
            writer.writerow(OUT_COLUMNS)
            for row in reader:
                total += 1
                reason, latency, loss, n = _match_row(
                    row, index, min_probes, max_gap_sec)
                out = dict(row)
                if reason == MATCHED:
                    if row["latency_ms"] != "" or row["e2e_loss_percent"] != "":
                        reason = EXISTING        # dolu hücre korunur
                    else:
                        out["latency_ms"] = ("%.3f" % latency
                                             if latency is not None else "")
                        out["e2e_loss_percent"] = "%.2f" % loss
                out["e2e_probes"] = str(n) if n else ""
                out["e2e_match"] = reason
                reasons[reason] += 1
                by_exp[row["experiment_id"]][reason] += 1
                writer.writerow([out.get(c, "") for c in OUT_COLUMNS])
        os.replace(tmp, output)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return {"rows": total, "reasons": dict(reasons),
            "by_experiment": {k: dict(v) for k, v in by_exp.items()},
            "probes_loaded": index.rows_loaded,
            "probes_rejected": index.rows_rejected,
            "probe_duplicates": index.duplicates}


def _match_row(row, index, min_probes, max_gap_sec):
    try:
        interval = float(row["interval_sec"])
        if not (interval > 0) or interval == float("inf"):
            raise ValueError
    except (ValueError, TypeError):
        return BAD_INTERVAL, None, None, 0
    try:
        end = parse_utc(row["timestamp_utc"])
    except ValueError:
        return BAD_TIMESTAMP, None, None, 0
    start = end - datetime.timedelta(seconds=interval)
    probes = index.window(row["experiment_id"], start, end)
    if probes is None:
        return NO_EXPERIMENT, None, None, 0
    return evaluate_window(probes, start, end, min_probes, max_gap_sec)


def format_summary(s):
    lines = ["port satırı: %d | yüklenen ping denemesi: %d (reddedilen %d, "
             "kopya %d)" % (s["rows"], s["probes_loaded"],
                            s["probes_rejected"], s["probe_duplicates"])]
    for reason, n in sorted(s["reasons"].items(), key=lambda kv: -kv[1]):
        lines.append("  %-15s %6d  (%.1f%%)" % (reason, n,
                                                100.0 * n / max(s["rows"], 1)))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("port_csv")
    ap.add_argument("ping_csv", nargs="+")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--min-probes", type=int, default=DEFAULT_MIN_PROBES)
    ap.add_argument("--max-gap", type=float, default=DEFAULT_MAX_GAP_SEC,
                    help="pencerede izin verilen en büyük deneme boşluğu (sn)")
    args = ap.parse_args(argv)
    try:
        s = match_files(args.port_csv, args.ping_csv, args.output,
                        args.min_probes, args.max_gap)
    except (ValueError, OSError) as exc:
        print("HATA: %s" % exc, file=sys.stderr)
        return 2
    print(format_summary(s))
    print("yazıldı: %s" % args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
