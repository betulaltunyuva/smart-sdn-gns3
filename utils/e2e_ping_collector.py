"""
Smart SDN (GNS3) - Aşama 9.8: uçtan uca (AlpineLinux-1 -> AlpineLinux-2)
ping ölçüm toplayıcı

Kaynak Alpine konteynerinde TEK paketlik ping'ler (`ping -c 1 -W <sn> HEDEF`)
sabit aralıkla çalıştırır; her denemeyi ayrı bir CSV satırı olarak kaydeder.
Port verisi (dataset_collector) ile ilişkilendirme ayrı bir adımdır
(utils/e2e_matcher.py).

Tasarım ilkeleri:
  * Salt ölçümdür. Yalnızca `docker exec <konteyner> ping ...` çalıştırılır.
    Konteyner/GNS3 düğümü durdurulmaz, başlatılmaz, bağlantılara dokunulmaz.
    Controller ve agent'lara hiçbir bağımlılık yoktur.
  * RTT yalnızca ping çıktısından okunur; saat farkından hesaplanmaz.
  * Üç durum vardır:
      reply  yanıt geldi (rtt_ms dolu)
      loss   ağ yanıt vermedi (%100 kayıp / zaman aşımı / ulaşılamaz)
      error  ÖLÇÜM yapılamadı (docker exec başarısız, konteyner yok, komut
             bulunamadı, çıktı anlaşılamadı). Kayıp SAYILMAZ; eşleştirmede
             o pencere güvenilmez kabul edilir. Zaman aşımı (detail=
             exec_timeout) ve aşırı gecikme (detail=exec_overrun) da error.
  * Bir deneme en fazla ping -W + 1 sn sürer; takılırsa süreç grubu öldürülür.
    Kaçırılan slotlar ATLANIR (satır yazılmaz, slots_skipped sayılır).
  * Zaman damgaları UTC ve toplayıcı makinenin duvar saatidir. Port verisini
    toplayan controller ile AYNI makinede/saatte çalıştırılmalıdır.
  * Mevcut CSV'ler değiştirilmez; dosya varsa satırlar eklenir, başlığı
    farklıysa zaman damgalı yeni dosyaya yazılır.

Kullanım (proje kökünden):
    python3 -m utils.e2e_ping_collector check --src-container <ad|id> --dst-ip A.B.C.D
    python3 -m utils.e2e_ping_collector run --experiment-id normal_t2 \\
        --src-container <ad|id> --dst-ip A.B.C.D --duration 300 \\
        -o datasets/e2e_ping_normal_t2.csv
  Konteyner kimliği .gns3 dosyasından da okunabilir:
        --gns3-file gns3/Smart_SDN_MultiAgent_v2_Work.gns3 --src-node AlpineLinux-1
"""

import argparse
import csv
import datetime
import importlib.util
import ipaddress
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)

DEFAULT_OUT_DIR = os.path.join("datasets")
DEFAULT_INTERVAL_SEC = 1.0
DEFAULT_TIMEOUT_SEC = 1          # ping -W (tam sayı sn; busybox/iputils)
# Bir denemenin kesin üst süresi = ping -W + EXEC_GRACE_SEC (docker exec
# başlatma/dönüş payı). Aşılırsa süreç grubu öldürülür, deneme `error` olur.
DEFAULT_EXEC_GRACE_SEC = 1.0
# Kill sonrası bile bu kadar daha aşılırsa (host takılması vb.) deneme, çıktısı
# okunabilse de güvenilmez sayılıp `error` yazılır.
OVERRUN_TOLERANCE_SEC = 1.5
EXEC_TIMEOUT_RC = 124            # default_exec'in zaman aşımı işareti
MAX_CONSECUTIVE_WRITE_ERRORS = 5

REPLY = "reply"
LOSS = "loss"
ERROR = "error"
STATUSES = (REPLY, LOSS, ERROR)

COLUMNS = (
    "run_id", "experiment_id", "probe_seq",
    "t_sent_utc", "t_end_utc",
    "src_node", "dst_ip", "status", "rtt_ms", "detail", "host",
)

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_BUSYBOX_REPLY_RE = re.compile(
    r"bytes from\s+(?P<ip>[\d.]+):?\s+.*?time=(?P<rtt>\d+(?:\.\d+)?)\s*ms")
_LOSS_RE = re.compile(r"(?:^|[\s,])100(?:\.0+)?%\s+packet loss"
                      r"|\b0\s+packets received\b")
_UNREACH_RE = re.compile(r"unreachable", re.IGNORECASE)
_SUMMARY_RE = re.compile(r"packets transmitted", re.IGNORECASE)


# ----------------------------------------------------------------------
# Yardımcılar
# ----------------------------------------------------------------------
def load_ping_analyzer():
    """deneyler/ping_analyzer.py'yi (paket değil) dosya yolundan yükler."""
    path = os.path.join(PROJECT, "deneyler", "ping_analyzer.py")
    spec = importlib.util.spec_from_file_location("ping_analyzer_s98", path)
    module = importlib.util.module_from_spec(spec)
    # @dataclass sys.modules'ta modülü arar
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


def iso(dt):
    return dt.astimezone(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def validate_ipv4(text):
    try:
        return str(ipaddress.IPv4Address(text.strip()))
    except (ValueError, AttributeError):
        raise ValueError("geçersiz IPv4 adresi: %r" % (text,))


def validate_name(text, what="ad"):
    if not isinstance(text, str) or not _NAME_RE.match(text):
        raise ValueError("geçersiz %s: %r" % (what, text))
    return text


def container_from_gns3(gns3_path, node_name):
    """.gns3 dosyasından (salt okunur) docker düğümünün container_id'si."""
    with open(gns3_path, encoding="utf-8") as f:
        data = json.load(f)
    for node in data.get("topology", {}).get("nodes", []):
        if node.get("name") == node_name:
            if node.get("node_type") != "docker":
                raise ValueError("%s bir docker düğümü değil" % node_name)
            cid = (node.get("properties") or {}).get("container_id")
            if not cid:
                raise ValueError("%s için container_id yok" % node_name)
            return validate_name(cid, "container_id")
    raise ValueError("%s düğümü %s içinde bulunamadı"
                     % (node_name, gns3_path))


# ----------------------------------------------------------------------
# Tek paket ping çıktısının sınıflandırılması
# ----------------------------------------------------------------------
def classify_probe(returncode, stdout, stderr, dst_ip, analyzer=None):
    """(status, rtt_ms, detail) döner. Bkz. modül açıklaması.

    Önce mevcut ping_analyzer ayrıştırıcısı (iputils: icmp_seq=..) denenir,
    sonra Alpine/busybox biçimi (seq=..)."""
    # Zaman aşımına uğrayan docker exec ağ kaybı DEĞİL, ölçüm hatasıdır
    if returncode == EXEC_TIMEOUT_RC:
        return ERROR, None, "exec_timeout"
    text = "%s\n%s" % (stdout or "", stderr or "")
    pa = analyzer or load_ping_analyzer()

    log = pa.parse_ping_text(text, target=dst_ip)
    for rec in log.records:
        if rec.status == pa.REPLY and rec.rtt_ms is not None:
            return REPLY, rec.rtt_ms, "iputils"
    for line in text.splitlines():
        m = _BUSYBOX_REPLY_RE.search(line)
        if m and m.group("ip") == dst_ip:
            return REPLY, float(m.group("rtt")), "busybox"

    if returncode == 127 or "not found" in text or "No such container" in text:
        return ERROR, None, "komut/konteyner bulunamadı"
    if "Error response from daemon" in text or "permission denied" in text:
        return ERROR, None, "docker hatası"
    if "bad address" in text or "Name or service not known" in text:
        return ERROR, None, "adres çözülemedi"
    if _LOSS_RE.search(text):
        return LOSS, None, ("unreachable" if _UNREACH_RE.search(text)
                            else "timeout")
    if _UNREACH_RE.search(text):
        # Yerel/ara düğüm "ulaşılamıyor" dedi: uçtan uca erişim yok
        return LOSS, None, "unreachable"
    if returncode == 1 and _SUMMARY_RE.search(text):
        return LOSS, None, "timeout"
    return ERROR, None, "çıktı anlaşılamadı (rc=%s)" % returncode


# ----------------------------------------------------------------------
# Çalıştırıcı
# ----------------------------------------------------------------------
def build_command(container, dst_ip, timeout_sec):
    """Çalıştırılacak TEK komut şablonu: shell yok, yalnız docker exec ping."""
    validate_name(container, "konteyner")
    dst_ip = validate_ipv4(dst_ip)
    timeout_sec = int(timeout_sec)
    if timeout_sec < 1:
        raise ValueError("timeout >= 1 sn olmalı")
    return ["docker", "exec", container, "ping", "-c", "1",
            "-W", str(timeout_sec), dst_ip]


def default_exec(argv, timeout):
    """subprocess ile çalıştırır -> (returncode, stdout, stderr).

    Süre dolarsa komut kendi süreç grubuyla SIGKILL'lenir ve beklemesi de
    sınırlıdır (subprocess.run'daki kill sonrası sınırsız bekleme yok);
    (EXEC_TIMEOUT_RC, "", "exec_timeout") döner."""
    try:
        p = subprocess.Popen(argv, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, universal_newlines=True,
                             start_new_session=True)
    except OSError as exc:
        return 127, "", "not found: %s" % exc
    try:
        out, err = p.communicate(timeout=timeout)
        return p.returncode, out, err
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            p.communicate(timeout=1.0)      # boruları boşalt; sınırlı bekle
        except (subprocess.TimeoutExpired, OSError, ValueError):
            pass
        return EXEC_TIMEOUT_RC, "", "exec_timeout"


class E2EPingCollector(object):
    """Sabit aralıklı tek paketlik ping'leri CSV'ye yazar."""

    def __init__(self, path, experiment_id, src_container, dst_ip,
                 src_node="AlpineLinux-1", interval_sec=DEFAULT_INTERVAL_SEC,
                 timeout_sec=DEFAULT_TIMEOUT_SEC, run_id=None,
                 executor=default_exec, clock=_utc_now,
                 monotonic=time.monotonic, sleep=time.sleep, logger=None,
                 analyzer=None, host=None,
                 exec_grace_sec=DEFAULT_EXEC_GRACE_SEC):
        self.experiment_id = validate_name(experiment_id, "experiment_id")
        self.dst_ip = validate_ipv4(dst_ip)
        self.src_node = validate_name(src_node, "src_node")
        self.command = build_command(src_container, self.dst_ip, timeout_sec)
        if interval_sec < timeout_sec:
            raise ValueError("interval (%.2f) >= timeout (%d) olmalı; aksi "
                             "halde denemeler üst üste biner"
                             % (interval_sec, timeout_sec))
        self.interval = float(interval_sec)
        self.timeout = int(timeout_sec)
        # Sert üst süre (eski: timeout + 5 sn); bkz. DEFAULT_EXEC_GRACE_SEC
        self.hard_timeout = self.timeout + float(exec_grace_sec)
        self.slots_skipped = 0
        self._exec, self._clock = executor, clock
        self._mono, self._sleep = monotonic, sleep
        self.analyzer = analyzer or load_ping_analyzer()
        self.host = host if host is not None else socket.gethostname()
        self.run_id = run_id or "e2e-" + clock().strftime("%Y%m%dT%H%M%SZ")
        self.path = path
        self.stop_requested = False
        self.counts = {REPLY: 0, LOSS: 0, ERROR: 0}
        self.write_errors = 0
        self._seq = 0
        self._file = self._writer = None
        self._open()

    # -- dosya ---------------------------------------------------------
    def _open(self):
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        exists = os.path.exists(self.path) and os.path.getsize(self.path) > 0
        if exists:
            with open(self.path, newline="", encoding="utf-8") as f:
                if next(csv.reader(f), None) != list(COLUMNS):
                    base, ext = os.path.splitext(self.path)
                    self.path = "%s.%s%s" % (
                        base, self._clock().strftime("%Y%m%dT%H%M%SZ"),
                        ext or ".csv")
                    exists = False
        self._file = open(self.path, "a", newline="", encoding="utf-8")
        self._writer = csv.writer(self._file, lineterminator="\n")
        if not exists:
            self._writer.writerow(COLUMNS)
            self._file.flush()

    def close(self):
        if self._file is not None:
            try:
                self._file.close()
            except OSError:
                pass
        self._file = self._writer = None

    # -- ölçüm ---------------------------------------------------------
    def probe_once(self):
        """Bir deneme yapar, satırı yazar, (status, rtt) döner."""
        t_sent = self._clock()
        m0 = self._mono()
        rc, out, err = self._exec(self.command, self.hard_timeout)
        elapsed = self._mono() - m0
        t_end = t_sent + datetime.timedelta(seconds=elapsed)
        status, rtt, detail = classify_probe(rc, out, err, self.dst_ip,
                                             self.analyzer)
        if elapsed > self.hard_timeout + OVERRUN_TOLERANCE_SEC:
            # Süreç/host takıldı: zamanlama güvenilmez; çıktı okunabilse de
            # bu deneme ne yanıt ne kayıp sayılır.
            status, rtt = ERROR, None
            detail = "exec_overrun %.1fs" % elapsed
        self._seq += 1
        self.counts[status] += 1
        row = [self.run_id, self.experiment_id, self._seq, iso(t_sent),
               iso(t_end), self.src_node, self.dst_ip, status,
               ("%.3f" % rtt) if rtt is not None else "", detail, self.host]
        try:
            self._writer.writerow(row)
            self._file.flush()
        except (OSError, ValueError):
            self.write_errors += 1
            if self.write_errors >= MAX_CONSECUTIVE_WRITE_ERRORS:
                self.stop_requested = True
        return status, rtt

    def run(self, duration_sec=None, count=None):
        """Süre dolana/sayıya ulaşana/stop_requested olana dek çalışır."""
        start = self._mono()
        next_t = start
        done = 0
        while not self.stop_requested:
            if count is not None and done >= count:
                break
            if duration_sec is not None and self._mono() - start >= duration_sec:
                break
            # Önceki deneme (veya takılma) bir ya da daha çok slotu kaçırdıysa
            # o slotlar ATLANIR: gerçekte yapılmayan deneme satırı yazılmaz,
            # takvim (ızgara) kaymaz, birikmiş denemeler peş peşe atılmaz.
            late = self._mono() - next_t
            if late >= self.interval:
                missed = int(late // self.interval)
                self.slots_skipped += missed
                next_t += missed * self.interval
            self.probe_once()
            done += 1
            next_t += self.interval
            wait = next_t - self._mono()
            if wait > 0:
                self._sleep(wait)
        return dict(self.counts)

    def summary(self):
        """Çalışma özeti: mevcut ping_analyzer istatistikleriyle."""
        pa = self.analyzer
        return summarize_file(self.path, pa, run_id=self.run_id)


# ----------------------------------------------------------------------
# Özet
# ----------------------------------------------------------------------
def summarize_file(path, analyzer=None, run_id=None):
    pa = analyzer or load_ping_analyzer()
    records, counts = [], {REPLY: 0, LOSS: 0, ERROR: 0}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if run_id and row.get("run_id") != run_id:
                continue
            st = row.get("status")
            if st not in counts:
                continue
            counts[st] += 1
            if st == REPLY:
                try:
                    records.append(pa.PingRecord(
                        int(row["probe_seq"]), pa.REPLY, float(row["rtt_ms"])))
                except (ValueError, KeyError):
                    pass
    valid = counts[REPLY] + counts[LOSS]
    return {
        "reply": counts[REPLY], "loss": counts[LOSS], "error": counts[ERROR],
        "loss_percent": (100.0 * counts[LOSS] / valid) if valid else None,
        "rtt": pa.rtt_stats(records),
    }


def format_summary(s):
    lines = ["yanıt=%d kayıp=%d ölçüm_hatası=%d"
             % (s["reply"], s["loss"], s["error"])]
    if s["loss_percent"] is not None:
        lines.append("kayıp %%: %.2f (hata satırları hariç)"
                     % s["loss_percent"])
    r = s["rtt"]
    if r["n"]:
        lines.append("RTT ms: min=%.3f ort=%.3f medyan=%.3f p95=%.3f "
                     "max=%.3f jitter=%s" % (
                         r["min"], r["ort"], r["medyan"], r["p95"], r["max"],
                         "%.3f" % r["jitter"] if r["jitter"] is not None
                         else "-"))
    return "\n".join(lines)


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def _resolve_container(args):
    if args.src_container:
        return validate_name(args.src_container, "konteyner")
    if args.gns3_file:
        return container_from_gns3(args.gns3_file, args.src_node)
    raise ValueError("--src-container veya --gns3-file gerekli")


def cmd_check(args, executor=default_exec):
    """Salt okunur ön kontrol: konteyner çalışıyor mu? Ping GÖNDERMEZ."""
    container = _resolve_container(args)
    validate_ipv4(args.dst_ip)
    rc, out, err = executor(
        ["docker", "inspect", "-f", "{{.State.Running}}", container], 10)
    if rc != 0 or out.strip() != "true":
        print("HAZIR DEĞİL: konteyner %s çalışmıyor/bulunamadı (%s)"
              % (container, (err or out).strip()))
        return 1
    print("konteyner %s çalışıyor. Ping gönderilmedi." % container)
    print("Komut şablonu: %s" % " ".join(
        build_command(container, args.dst_ip, args.timeout)))
    return 0


def cmd_run(args):
    container = _resolve_container(args)
    out = args.output or os.path.join(
        DEFAULT_OUT_DIR, "e2e_ping_%s.csv" % args.experiment_id)
    col = E2EPingCollector(
        out, args.experiment_id, container, args.dst_ip,
        src_node=args.src_node, interval_sec=args.interval,
        timeout_sec=args.timeout)

    def _stop(signum, frame):
        col.stop_requested = True
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    print("[E2E] başladı run=%s exp=%s -> %s" % (col.run_id,
                                                  col.experiment_id, col.path))
    col.run(duration_sec=args.duration, count=args.count)
    col.close()
    print("[E2E] bitti (atlanan slot: %d; yapılmayan denemeler CSV'ye "
          "yazılmaz)" % col.slots_skipped)
    print(format_summary(summarize_file(col.path, col.analyzer,
                                        run_id=col.run_id)))
    return 0


def build_parser():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("check", "run"):
        s = sub.add_parser(name)
        s.add_argument("--src-container")
        s.add_argument("--gns3-file")
        s.add_argument("--src-node", default="AlpineLinux-1")
        s.add_argument("--dst-ip", required=True)
        s.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SEC)
    r = sub.choices["run"]
    r.add_argument("--experiment-id", required=True)
    r.add_argument("--interval", type=float, default=DEFAULT_INTERVAL_SEC)
    r.add_argument("--duration", type=float,
                   help="saniye (veya --count)")
    r.add_argument("--count", type=int)
    r.add_argument("-o", "--output")
    sm = sub.add_parser("summary")
    sm.add_argument("csv_path")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "check":
            return cmd_check(args)
        if args.cmd == "summary":
            print(format_summary(summarize_file(args.csv_path)))
            return 0
        if args.duration is None and args.count is None:
            print("--duration veya --count verilmeli", file=sys.stderr)
            return 2
        return cmd_run(args)
    except (ValueError, OSError) as exc:
        print("HATA: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
