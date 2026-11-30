"""
Smart SDN (GNS3) - Aşama 9.8: kontrollü, geri alınabilir LOAD deneyi sürücüsü

AlpineLinux-1 -> AlpineLinux-2 arasında HIZ SINIRLI bir TCP akışı (nc) üretir;
aynı anda uçtan uca ping ölçer (utils/e2e_ping_collector.py), arayüz
sayaçlarından yükün GERÇEKTEN oluştuğunu doğrular ve tüm zamanları UTC yazar.

Zaman çizelgesi:  [ön ölçüm pre sn] [YÜK duration sn] [son ölçüm post sn]

Yük: her `period` sn'de `chunk` bayt (varsayılan 0,1 sn) -> bildirilen hız.
    docker exec <A1> sh -c "timeout D sh -c 'while :; do head -c N /dev/zero;
        sleep P; done' LOADEXP_<id> | nc -w 5 <A2_IP> <port>"
    docker exec <A2> sh -c "timeout D+20 nc -l -p <port> > /dev/null"
Hız uygulama tarafından sınırlıdır; ağı doyurmaz, tıkanıklık amaçlanmaz.

Güvenlik / geri alma
  * Yalnızca `docker exec` (ping, cat /proc/net/dev, pgrep/pkill nc, nc) ve
    `docker inspect/ps` kullanılır. GNS3, OVS, link, Controller ve ajanlara
    DOKUNULMAZ; hiçbir şey kurulmaz. Yük `timeout` ile kendiliğinden biter.
  * run için --confirm gerekir. Çıktı dosyaları varsa başlamaz (üzerine
    yazılmaz). Hız tavanı MAX_RATE_MBPS.
  * Ön kontrol (salt okunur): konteynerler, IP'ler, çalışan nc yok, Controller
    ONLINE + 4 switch + edge_count=4 kararlı, Controller'ın dataset ortamı bu
    deneyle UYUŞUYOR (kimlik, yol, bildirilen yük) -> başka deneye veri karışmaz.
  * Anında durdurma (abort): host/ döngü duraksaması, Controller durumu bayatlaması
    veya edge_count düşmesi, yüksek yük ortalaması, ping ölçüm hataları,
    gönderici/alıcı hatası, SIGINT/SIGTERM. Abort'ta gönderici öldürülür,
    nc kalmadığı doğrulanır, neden özete yazılır, anotasyon ÜRETİLMEZ.
  * `declared_load_mbps` operatörün bildirdiği hızdır; ölçüm değildir. Ölçülen
    değer ayrıca özette (measured_*) bulunur.

Çıktılar (out_dir, varsayılan datasets/):
    e2e_ping_<id>.csv         ping denemeleri (e2e_ping_collector biçimi)
    <id>_sayac.csv            A1 eth0 TX / A2 eth0 RX sayaç zaman çizelgesi
    <id>_ozet.json            zamanlar, ölçümler, doğrulama, abort nedeni
    annotations_<id>.csv      YALNIZ doğrulama geçtiyse: LOAD / traffic_generator
Port CSV'sini Controller yazar: <out_dir>/<id>_port.csv

Kullanım (proje kökünden):
    python3 -m utils.load_experiment plan
    python3 -m utils.load_experiment preflight
    python3 -m utils.load_experiment run --confirm
"""

import argparse
import csv
import datetime
import json
import os
import re
import signal
import statistics
import subprocess
import sys
import time

from utils import dataset_labels as dl
from utils import e2e_ping_collector as pc

DEFAULT_EXPERIMENT = "s98_load_t1"
DEFAULT_RATE_MBPS = 2.0
MAX_RATE_MBPS = 10.0
DEFAULT_PORT = 5001
SAMPLE_EVERY_SEC = 2.0
MIN_STABLE_SEC = 10
MAX_STATE_AGE_SEC = 10.0

# Canlı nc süreçleri: zombiler (PID 1 = sh onları toplamaz) SAYILMAZ.
# Çıktı boşsa canlı nc yok demektir.
LIVE_NC_SCRIPT = ("for p in $(pgrep -x nc); do grep -q '^State:.Z' "
                  "/proc/$p/status || echo $p; done; true")

OK = "OK"
FAIL = "FAIL"
WARN = "WARN"


def _utc():
    return datetime.datetime.now(datetime.timezone.utc)


# ----------------------------------------------------------------------
# Yapılandırma
# ----------------------------------------------------------------------
class Config(object):
    def __init__(self, src_container, dst_container, dst_ip,
                 experiment_id=DEFAULT_EXPERIMENT,
                 rate_mbps=DEFAULT_RATE_MBPS, duration_sec=60, pre_sec=15,
                 post_sec=15, port=DEFAULT_PORT, period_sec=0.1,
                 out_dir="datasets", state_path=os.path.join(
                     "runtime", "state.json"),
                 expected_edges=4, stability_sec=MIN_STABLE_SEC,
                 max_loadavg=6.0, max_ping_errors=2, stall_abort_sec=5.0,
                 tolerance=0.30, src_node="AlpineLinux-1",
                 dst_node="AlpineLinux-2"):
        self.src = pc.validate_name(src_container, "src konteyner")
        self.dst = pc.validate_name(dst_container, "dst konteyner")
        self.dst_ip = pc.validate_ipv4(dst_ip)
        self.experiment_id = pc.validate_name(experiment_id, "experiment_id")
        self.src_node = pc.validate_name(src_node, "src_node")
        self.dst_node = pc.validate_name(dst_node, "dst_node")
        self.rate_mbps = float(rate_mbps)
        if not (0 < self.rate_mbps <= MAX_RATE_MBPS):
            raise ValueError("hız 0 ile %.0f Mbps arasında olmalı"
                             % MAX_RATE_MBPS)
        self.duration = int(duration_sec)
        self.pre = int(pre_sec)
        self.post = int(post_sec)
        if not (5 <= self.duration <= 300):
            raise ValueError("süre 5-300 sn olmalı")
        if not (0 <= self.pre <= 120 and 0 <= self.post <= 120):
            raise ValueError("pre/post 0-120 sn olmalı")
        self.port = int(port)
        if not (1024 <= self.port <= 65535):
            raise ValueError("port 1024-65535 olmalı")
        self.period = float(period_sec)
        if not (0.01 <= self.period <= 1.0):
            raise ValueError("period 0.01-1.0 sn olmalı")
        self.chunk = int(round(self.rate_mbps * 1e6 / 8.0 * self.period))
        if self.chunk < 1:
            raise ValueError("hız/period için chunk < 1 bayt")
        self.out_dir = out_dir
        self.state_path = state_path
        self.expected_edges = int(expected_edges)
        self.stability_sec = int(stability_sec)
        self.max_loadavg = float(max_loadavg)
        self.max_ping_errors = int(max_ping_errors)
        self.stall_abort_sec = float(stall_abort_sec)
        self.tolerance = float(tolerance)

    @property
    def marker(self):
        return "LOADEXP_" + self.experiment_id

    def path(self, name):
        return os.path.join(self.out_dir, name.replace("<id>",
                                                       self.experiment_id))

    @property
    def files(self):
        return {
            "ping": self.path("e2e_ping_<id>.csv"),
            "counters": self.path("<id>_sayac.csv"),
            "summary": self.path("<id>_ozet.json"),
            "annotation": self.path("annotations_<id>.csv"),
        }

    @property
    def port_csv(self):
        return self.path("<id>_port.csv")

    # -- komutlar (tek kaynak; plan/run aynı şablonu kullanır) ----------
    def sender_script(self):
        return ("timeout %d sh -c 'while :; do head -c %d /dev/zero; "
                "sleep %s; done' %s | nc -w 5 %s %d"
                % (self.duration, self.chunk, repr(self.period),
                   self.marker, self.dst_ip, self.port))

    def sender_cmd(self):
        return ["docker", "exec", self.src, "sh", "-c", self.sender_script()]

    def receiver_cmd(self):
        return ["docker", "exec", self.dst, "sh", "-c",
                "timeout %d nc -l -p %d > /dev/null"
                % (self.duration + 20, self.port)]

    def kill_cmds(self):
        out = []
        for c in (self.src, self.dst):
            out.append(["docker", "exec", c, "sh", "-c",
                        # [L] kalıbı: bu kabuğun kendi komut satırıyla
                        # eşleşip kendini öldürmesin
                        "pkill -f '[L]%s'; pkill -x nc; true"
                        % self.marker[1:]])
        return out

    def plan_text(self):
        lines = ["Deney: %s | %.2f Mbps (bildirilen) | yük %d sn | ön %d sn | "
                 "son %d sn" % (self.experiment_id, self.rate_mbps,
                                self.duration, self.pre, self.post),
                 "chunk=%d bayt / %.3f sn" % (self.chunk, self.period),
                 "Ping: " + " ".join(pc.build_command(self.src, self.dst_ip,
                                                      1)),
                 "Alıcı: " + " ".join(self.receiver_cmd()),
                 "Gönderici: " + " ".join(self.sender_cmd()),
                 "Sayaç: docker exec <A1|A2> cat /proc/net/dev (her %.0f sn)"
                 % SAMPLE_EVERY_SEC]
        for k in self.kill_cmds():
            lines.append("Abort/temizlik: " + " ".join(k))
        for k, v in self.files.items():
            lines.append("Çıktı %-10s %s" % (k, v))
        lines.append("Port CSV (Controller yazar): %s" % self.port_csv)
        return "\n".join(lines)


# ----------------------------------------------------------------------
# Ayrıştırıcılar / saf hesaplar
# ----------------------------------------------------------------------
def parse_net_dev(text, iface="eth0"):
    """/proc/net/dev -> {rx_bytes, rx_packets, tx_bytes, tx_packets} | None."""
    for line in (text or "").splitlines():
        name, sep, rest = line.partition(":")
        if sep and name.strip() == iface:
            f = rest.split()
            try:
                return {"rx_bytes": int(f[0]), "rx_packets": int(f[1]),
                        "tx_bytes": int(f[8]), "tx_packets": int(f[9])}
            except (IndexError, ValueError):
                return None
    return None


def interval_rates(samples, key):
    """[(t_mono_sn, sayaç_dict)] -> [(t_son, Mbps)] ardışık fark hızları."""
    out = []
    for (t0, c0), (t1, c1) in zip(samples, samples[1:]):
        dt = t1 - t0
        if dt > 0:
            out.append((t1, (c1[key] - c0[key]) * 8.0 / dt / 1e6))
    return out


def phase_stats(ping_csv, t_start, t_end):
    """[t_start, t_end) aralığındaki denemeler: yanıt/kayıp/hata, RTT, kayıp %."""
    pa = pc.load_ping_analyzer()
    counts = {pc.REPLY: 0, pc.LOSS: 0, pc.ERROR: 0}
    recs = []
    with open(ping_csv, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                t = dl.parse_utc(row["t_sent_utc"])
            except ValueError:
                continue
            if not (t_start <= t < t_end) or row["status"] not in counts:
                continue
            counts[row["status"]] += 1
            if row["status"] == pc.REPLY:
                recs.append(pa.PingRecord(int(row["probe_seq"]), pa.REPLY,
                                          float(row["rtt_ms"])))
    valid = counts[pc.REPLY] + counts[pc.LOSS]
    st = pa.rtt_stats(recs)
    return {"reply": counts[pc.REPLY], "loss": counts[pc.LOSS],
            "error": counts[pc.ERROR],
            "loss_percent": (100.0 * counts[pc.LOSS] / valid) if valid
            else None,
            "rtt_mean_ms": st["ort"], "rtt_p95_ms": st["p95"],
            "rtt_max_ms": st["max"]}


def port_stats(port_csv, experiment_id, t_start, t_end, declared_expected):
    """Controller port CSV'sinde [t_start, t_end) penceresi (salt okunur)."""
    if not os.path.exists(port_csv):
        return {"available": False, "reason": "port CSV yok"}
    per_port = {}
    declared_vals = set()
    rows = 0
    with open(port_csv, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("experiment_id") != experiment_id:
                continue
            try:
                t = dl.parse_utc(r["timestamp_utc"])
                thr = float(r["throughput_mbps"])
            except (ValueError, KeyError):
                continue
            if not (t_start <= t < t_end):
                continue
            rows += 1
            declared_vals.add(r.get("declared_load_mbps", ""))
            per_port.setdefault((r["dpid"], r["port_no"]), []).append(thr)
    if not rows:
        return {"available": False, "reason": "pencerede port satırı yok"}
    med = {"%s/%s" % k: statistics.median(v) for k, v in per_port.items()}
    best = max(med.items(), key=lambda kv: kv[1])
    return {"available": True, "rows": rows,
            "max_port_median_throughput_mbps": best[1], "max_port": best[0],
            "declared_values_in_csv": sorted(declared_vals),
            "declared_matches": declared_vals == {"%.6f" % declared_expected}}


# ----------------------------------------------------------------------
# Deney
# ----------------------------------------------------------------------
class LoadExperiment(object):
    def __init__(self, cfg, docker=pc.default_exec, popen=None,
                 state_fn=None, environ_fn=None, loadavg_fn=None,
                 clock=_utc, mono=time.monotonic, sleep=time.sleep,
                 wall=time.time, log=print):
        self.cfg = cfg
        self.docker = docker
        self.popen = popen or self._default_popen
        self.state_fn = state_fn or self._read_state
        self.environ_fn = environ_fn or self._read_environ
        self.loadavg_fn = loadavg_fn or self._read_loadavg
        self.clock, self.mono, self.sleep, self.wall = clock, mono, sleep, wall
        self.log = log
        self.stop_requested = False
        self.abort_reason = None
        self.sender = self.receiver = None
        self.collector = None
        self.samples = []          # (mono, utc, phase, a1, a2)
        self.summary = {}
        self._ping_errors = 0

    # -- varsayılan (gerçek) bağımlılıklar ------------------------------
    @staticmethod
    def _default_popen(argv):
        return subprocess.Popen(argv, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE,
                                start_new_session=True,
                                universal_newlines=True)

    def _read_state(self):
        with open(self.cfg.state_path, encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def _read_environ(pid):
        with open("/proc/%d/environ" % int(pid), "rb") as f:
            raw = f.read().decode("utf-8", "replace")
        return dict(p.split("=", 1) for p in raw.split("\0") if "=" in p)

    @staticmethod
    def _read_loadavg():
        with open("/proc/loadavg") as f:
            return float(f.read().split()[0])

    def _dx(self, argv, timeout=10):
        return self.docker(argv, timeout)

    def _live_nc(self, cid):
        """Canlı (zombi olmayan) nc PID listesi; okunamazsa None."""
        rc, out, _ = self._dx(["docker", "exec", cid, "sh", "-c",
                               LIVE_NC_SCRIPT])
        return out.split() if rc == 0 else None

    # -- Ön kontrol (salt okunur) ---------------------------------------
    def preflight(self, check_outputs=True):
        """[(durum, mesaj)] döner; FAIL varsa deney başlatılmaz."""
        c, res = self.cfg, []

        def add(status, msg):
            res.append((status, msg))

        for name, cid in (("A1", c.src), ("A2", c.dst)):
            rc, out, _ = self._dx(["docker", "inspect", "-f",
                                   "{{.State.Running}}", cid])
            add(OK if rc == 0 and out.strip() == "true" else FAIL,
                "%s konteyner çalışıyor (%s)" % (name, cid))
        rc, out, _ = self._dx(["docker", "exec", c.dst, "ip", "-4", "-o",
                               "addr", "show", "eth0"])
        add(OK if rc == 0 and (c.dst_ip + "/") in out else FAIL,
            "A2 eth0 IP = %s" % c.dst_ip)
        for name, cid in (("A1", c.src), ("A2", c.dst)):
            add(OK if self._live_nc(cid) == [] else FAIL,
                "%s üzerinde çalışan (canlı) nc yok" % name)
            rc, out, _ = self._dx(["docker", "exec", cid, "cat",
                                   "/proc/net/dev"])
            add(OK if rc == 0 and parse_net_dev(out) else FAIL,
                "%s eth0 sayaçları okunabiliyor" % name)

        if check_outputs:
            for k, p in c.files.items():
                add(FAIL if os.path.exists(p) else OK,
                    "çıktı yok (üzerine yazılmaz): %s" % p)

        add(*self._check_controller_env())
        res.extend(self._check_controller_stable())
        try:
            la = self.loadavg_fn()
            add(OK if la <= c.max_loadavg else FAIL,
                "yük ortalaması %.2f <= %.1f" % (la, c.max_loadavg))
        except (OSError, ValueError) as exc:
            add(WARN, "loadavg okunamadı: %s" % exc)
        return res

    def _check_controller_env(self):
        c = self.cfg
        try:
            st = self.state_fn()
            pid = st["controller"]["pid"]
            env = self.environ_fn(pid)
        except (OSError, ValueError, KeyError) as exc:
            return FAIL, "Controller ortamı okunamadı: %s" % exc
        want = {"SDN_DATASET": "1",
                "SDN_DATASET_EXPERIMENT": c.experiment_id,
                "SDN_DATASET_PATH": c.port_csv}
        bad = ["%s=%r (beklenen %r)" % (k, env.get(k), v)
               for k, v in want.items() if env.get(k) != v]
        try:
            declared = float(env.get("SDN_DATASET_LOAD_MBPS", ""))
            if abs(declared - c.rate_mbps) > 1e-9:
                bad.append("SDN_DATASET_LOAD_MBPS=%s (beklenen %s)"
                           % (declared, c.rate_mbps))
        except ValueError:
            bad.append("SDN_DATASET_LOAD_MBPS=%r (beklenen %s)"
                       % (env.get("SDN_DATASET_LOAD_MBPS"), c.rate_mbps))
        if bad:
            return FAIL, ("Controller dataset ortamı bu deneyle uyuşmuyor: "
                          + "; ".join(bad))
        return OK, ("Controller (pid %s) dataset ortamı uyuşuyor" % pid)

    def _controller_health(self):
        """(sorun_metni|None, edge_count)"""
        try:
            st = self.state_fn()
            age = self.wall() - float(st["timestamp"])
            edges = st["topology"]["edge_count"]
            connected = sum(1 for s in st["switches"] if s.get("connected"))
            status = st["controller"]["status"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return "state.json okunamadı: %s" % exc, None
        if status != "ONLINE":
            return "controller durumu %s" % status, edges
        if age > MAX_STATE_AGE_SEC:
            return "state.json %.1f sn bayat" % age, edges
        if edges != self.cfg.expected_edges:
            return "edge_count=%s (beklenen %d)" % (
                edges, self.cfg.expected_edges), edges
        if connected != 4:
            return "bağlı switch=%d" % connected, edges
        return None, edges

    def _check_controller_stable(self):
        res = []
        bad = None
        for i in range(max(self.cfg.stability_sec, 1)):
            bad, _ = self._controller_health()
            if bad:
                break
            if i < self.cfg.stability_sec - 1:
                self.sleep(1.0)
        res.append((FAIL if bad else OK,
                    "Controller ONLINE, 4 switch, edge_count=%d %d sn kararlı"
                    % (self.cfg.expected_edges, self.cfg.stability_sec)
                    if not bad else "Controller kararsız: %s" % bad))
        return res

    # -- sayaçlar -------------------------------------------------------
    def _sample(self, phase):
        c = self.cfg
        vals = []
        for cid in (c.src, c.dst):
            rc, out, _ = self._dx(["docker", "exec", cid, "cat",
                                   "/proc/net/dev"], 5)
            vals.append(parse_net_dev(out) if rc == 0 else None)
        if not all(vals):
            return None
        s = (self.mono(), self.clock(), phase, vals[0], vals[1])
        self.samples.append(s)
        return s

    # -- yürütme --------------------------------------------------------
    def _abort(self, reason):
        if not self.abort_reason:
            self.abort_reason = reason
            self.log("[LOAD] ABORT: %s" % reason)
        self._kill_load()

    def _kill_load(self):
        for p in (self.sender, self.receiver):
            if p is not None and p.poll() is None:
                try:
                    p.terminate()
                except OSError:
                    pass
        for argv in self.cfg.kill_cmds():
            self._dx(argv, 10)

    def _cleanup(self):
        """Gönderici/alıcıyı durdur; nc kalmadığını doğrula."""
        self._kill_load()
        ok = True
        for p in (self.sender, self.receiver):
            if p is not None:
                try:
                    p.wait(timeout=3)
                except Exception:
                    try:
                        p.kill()
                    except OSError:
                        pass
        for cid in (self.cfg.src, self.cfg.dst):
            if self._live_nc(cid) != []:
                ok = False
        if self.collector is not None:
            self.collector.close()
        return ok

    def run(self):
        c = self.cfg
        pre = self.preflight()
        for st, msg in pre:
            self.log("[ÖN KONTROL] %-4s %s" % (st, msg))
        self.summary = {
            "experiment_id": c.experiment_id,
            "declared_load_mbps": c.rate_mbps,
            "config": {"duration_sec": c.duration, "pre_sec": c.pre,
                       "post_sec": c.post, "chunk_bytes": c.chunk,
                       "period_sec": c.period, "dst_ip": c.dst_ip,
                       "port": c.port},
            "preflight": [list(x) for x in pre],
            "aborted": False, "abort_reason": None, "started": False}
        if any(s == FAIL for s, _ in pre):
            self.summary.update(aborted=True, abort_reason="preflight_failed")
            return self.summary
        cleanup_ok = False
        try:
            self._execute()
        except Exception as exc:       # beklenmeyen: güvenli dur
            self._abort("exception: %r" % (exc,))
        finally:
            cleanup_ok = self._cleanup()
        self.summary["cleanup_no_nc_left"] = cleanup_ok
        self._finalize()
        return self.summary

    def _execute(self):
        c = self.cfg
        os.makedirs(c.out_dir, exist_ok=True)
        self.collector = pc.E2EPingCollector(
            c.files["ping"], c.experiment_id, c.src, c.dst_ip,
            src_node=c.src_node, executor=self.docker, clock=self.clock,
            monotonic=self.mono, sleep=self.sleep)
        self.summary["started"] = True
        t0 = self.mono()
        self.summary["ping_start_utc"] = pc.iso(self.clock())
        phase, post_start, load_m0 = "pre", None, None
        next_t, tick = t0, 0
        before = after = None
        sender_m0 = sender_m1 = None
        next_sample = t0

        while not self.stop_requested and not self.abort_reason:
            now = self.mono()
            late = now - next_t
            if late >= self.collector.interval:
                missed = int(late // self.collector.interval)
                self.collector.slots_skipped += missed
                next_t += missed * self.collector.interval
            if late >= c.stall_abort_sec:
                self._abort("host_stall: döngü %.1f sn geç kaldı" % late)
                break

            status, _ = self.collector.probe_once()
            if status == pc.ERROR:
                self._ping_errors += 1
                if self._ping_errors >= c.max_ping_errors:
                    self._abort("ping_errors: %d ölçüm hatası"
                                % self._ping_errors)
                    break

            bad, _ = self._controller_health()
            if bad:
                self._abort("controller: %s" % bad)
                break
            try:
                la = self.loadavg_fn()
                if la > c.max_loadavg:
                    self._abort("high_load: loadavg %.2f" % la)
                    break
            except (OSError, ValueError):
                pass

            now = self.mono()
            if now >= next_sample:
                self._sample(phase)
                next_sample = now + SAMPLE_EVERY_SEC

            elapsed = self.mono() - t0
            if phase == "pre" and elapsed >= c.pre:
                before = self._sample("pre")
                if before is None:
                    self._abort("sayaç okunamadı (yük başlamadan)")
                    break
                self.receiver = self.popen(c.receiver_cmd())
                self.sleep(1.0)
                if self.receiver.poll() is not None:
                    self._abort("receiver_failed: alıcı hemen çıktı")
                    break
                self.summary["load_start_utc"] = pc.iso(self.clock())
                sender_m0 = self.mono()
                self.sender = self.popen(c.sender_cmd())
                phase = "load"
                self.log("[LOAD] yük başladı %s" % self.summary[
                    "load_start_utc"])
            elif phase == "load":
                rc = self.sender.poll()
                if rc is not None:
                    sender_m1 = self.mono()
                    self.summary["load_end_utc"] = pc.iso(self.clock())
                    self.summary["sender_rc"] = rc
                    after = self._sample("load_end")
                    if rc != 0 or after is None:
                        self._abort("sender_failed: rc=%s" % rc
                                    if rc != 0 else "sayaç okunamadı")
                        break
                    phase, post_start = "post", self.mono()
                    self.log("[LOAD] yük bitti %s"
                             % self.summary["load_end_utc"])
                elif self.mono() - sender_m0 > c.duration + 8:
                    self._abort("sender_overrun: gönderici süresinde "
                                "bitmedi")
                    break
            elif phase == "post" and self.mono() - post_start >= c.post:
                break

            next_t += self.collector.interval
            wait = next_t - self.mono()
            if wait > 0:
                self.sleep(wait)
            tick += 1

        if self.stop_requested and not self.abort_reason:
            self._abort("operator_stop")
        self.summary["ping_end_utc"] = pc.iso(self.clock())
        self.summary["slots_skipped"] = self.collector.slots_skipped
        if before is not None and after is not None and not self.abort_reason:
            self.summary["_window"] = (before, after, sender_m0, sender_m1)

    # -- doğrulama + çıktılar -------------------------------------------
    def _finalize(self):
        c, s = self.cfg, self.summary
        window = s.pop("_window", None)
        s["aborted"] = bool(self.abort_reason)
        s["abort_reason"] = self.abort_reason
        self._write_counters()
        verdict = {}
        if window:
            before, after, m0, m1 = window
            dur = m1 - m0
            tx = after[3]["tx_bytes"] - before[3]["tx_bytes"]
            rx = after[4]["rx_bytes"] - before[4]["rx_bytes"]
            tx_mbps = tx * 8.0 / dur / 1e6
            rx_mbps = rx * 8.0 / dur / 1e6
            s.update(sender_wall_sec=round(dur, 3),
                     measured_a1_tx_mbps=round(tx_mbps, 4),
                     measured_a2_rx_mbps=round(rx_mbps, 4),
                     a1_tx_bytes=tx, a2_rx_bytes=rx,
                     a1_tx_packets=after[3]["tx_packets"]
                     - before[3]["tx_packets"],
                     a2_rx_packets=after[4]["rx_packets"]
                     - before[4]["rx_packets"])
            rel = abs(tx_mbps - c.rate_mbps) / c.rate_mbps
            verdict["rate_within_tolerance"] = rel <= c.tolerance
            verdict["rx_matches_tx"] = tx > 0 and rx >= 0.95 * tx
            inner = [(t, m) for t, m in interval_rates(
                [(x[0], x[3]) for x in self.samples
                 if before[0] <= x[0] <= after[0]], "tx_bytes")][1:-1]
            if inner:
                s["load_interval_mbps_min"] = round(min(m for _, m in inner), 4)
                s["load_interval_mbps_max"] = round(max(m for _, m in inner), 4)
                verdict["no_stall_during_load"] = min(
                    m for _, m in inner) >= 0.25 * c.rate_mbps
            else:
                verdict["no_stall_during_load"] = None
            t_ls = dl.parse_utc(s["load_start_utc"])
            t_le = dl.parse_utc(s["load_end_utc"])
            t_ps = dl.parse_utc(s["ping_start_utc"])
            t_pe = dl.parse_utc(s["ping_end_utc"]) + datetime.timedelta(
                seconds=1)
            s["ping"] = {
                "pre": phase_stats(c.files["ping"], t_ps, t_ls),
                "load": phase_stats(c.files["ping"], t_ls, t_le),
                "post": phase_stats(c.files["ping"], t_le, t_pe)}
            s["port_stats"] = port_stats(c.port_csv, c.experiment_id, t_ls,
                                         t_le, c.rate_mbps)
            ps = s["port_stats"]
            if ps.get("available"):
                s["port_stats_vs_measured_ratio"] = round(
                    ps["max_port_median_throughput_mbps"] / tx_mbps, 3)
                verdict["port_stats_consistent"] = \
                    0.5 <= s["port_stats_vs_measured_ratio"] <= 1.5
                verdict["declared_load_in_port_csv"] = ps["declared_matches"]
            else:
                verdict["port_stats_consistent"] = None   # bilinmiyor
            s["load_verified"] = all(
                verdict[k] for k in ("rate_within_tolerance", "rx_matches_tx"))
            s["load_verified"] = bool(s["load_verified"]) and \
                verdict["no_stall_during_load"] is not False and \
                s["cleanup_no_nc_left"]
        else:
            s["load_verified"] = False
        s["verdict"] = verdict
        s["annotation_written"] = False
        if s["load_verified"] and not s["aborted"]:
            self._write_annotation()
        with open(c.files["summary"], "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2, ensure_ascii=False)
            f.write("\n")

    def _write_counters(self):
        if not self.samples:
            return
        with open(self.cfg.files["counters"], "w", newline="",
                  encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(("t_utc", "phase", "a1_tx_bytes", "a1_tx_packets",
                        "a2_rx_bytes", "a2_rx_packets"))
            for _, utc, phase, a1, a2 in self.samples:
                w.writerow((pc.iso(utc), phase, a1["tx_bytes"],
                            a1["tx_packets"], a2["rx_bytes"],
                            a2["rx_packets"]))

    def _write_annotation(self):
        c, s = self.cfg, self.summary
        row = {
            "experiment_id": c.experiment_id,
            "start_utc": s["load_start_utc"], "end_utc": s["load_end_utc"],
            "label": dl.LOAD, "evidence_type": "traffic_generator",
            "evidence_note": ("nc TCP, bildirilen %.2f Mbps; olculen A1 TX "
                              "%.3f Mbps, A2 RX %.3f Mbps (sayac); tikaniklik "
                              "kaniti yok" % (c.rate_mbps,
                                              s["measured_a1_tx_mbps"],
                                              s["measured_a2_rx_mbps"]))}
        dl.validate_annotation(row)
        with open(c.files["annotation"], "x", newline="",
                  encoding="utf-8") as f:
            w = csv.DictWriter(f, dl.ANNOTATION_COLUMNS, lineterminator="\n")
            w.writeheader()
            w.writerow(row)
        s["annotation_written"] = True


def format_report(s):
    lines = ["Deney %s: %s" % (s["experiment_id"],
                               "ABORT (%s)" % s["abort_reason"]
                               if s.get("aborted") else "TAMAMLANDI")]
    for k in ("ping_start_utc", "load_start_utc", "load_end_utc",
              "ping_end_utc", "declared_load_mbps", "measured_a1_tx_mbps",
              "measured_a2_rx_mbps", "slots_skipped", "load_verified",
              "annotation_written", "cleanup_no_nc_left"):
        if k in s:
            lines.append("  %-22s %s" % (k, s[k]))
    for name, p in (s.get("ping") or {}).items():
        lines.append("  ping %-5s yanıt=%d kayıp=%d hata=%d kayıp%%=%s "
                     "RTT ort=%s p95=%s" % (
                         name, p["reply"], p["loss"], p["error"],
                         "-" if p["loss_percent"] is None
                         else "%.2f" % p["loss_percent"],
                         "-" if p["rtt_mean_ms"] is None
                         else "%.2f" % p["rtt_mean_ms"],
                         "-" if p["rtt_p95_ms"] is None
                         else "%.2f" % p["rtt_p95_ms"]))
    if s.get("verdict"):
        lines.append("  doğrulama: %s" % json.dumps(s["verdict"]))
    if s.get("port_stats"):
        lines.append("  port istatistiği: %s" % json.dumps(s["port_stats"]))
    return "\n".join(lines)


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def resolve_container(node, docker=pc.default_exec):
    rc, out, err = docker(["docker", "ps", "--format", "{{.Names}}",
                           "--filter", "name=^GNS3\\.%s\\." % node], 10)
    names = [n for n in out.split() if n]
    if rc != 0 or len(names) != 1:
        raise ValueError("%s için tek bir çalışan konteyner bulunamadı (%s)"
                         % (node, names or err.strip()))
    return names[0]


def detect_ip(container, docker=pc.default_exec):
    rc, out, _ = docker(["docker", "exec", container, "ip", "-4", "-o",
                         "addr", "show", "eth0"], 10)
    m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)/", out or "")
    if rc != 0 or not m:
        raise ValueError("%s eth0 IP'si okunamadı" % container)
    return m.group(1)


def build_config(args, docker=pc.default_exec):
    src = args.src_container or resolve_container(args.src_node, docker)
    dst = args.dst_container or resolve_container(args.dst_node, docker)
    ip = args.dst_ip or detect_ip(dst, docker)
    return Config(src, dst, ip, experiment_id=args.experiment_id,
                  rate_mbps=args.rate_mbps, duration_sec=args.duration,
                  pre_sec=args.pre, post_sec=args.post, port=args.port,
                  out_dir=args.out_dir, src_node=args.src_node,
                  dst_node=args.dst_node, max_loadavg=args.max_loadavg)


def build_parser():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("cmd", choices=("plan", "preflight", "run"))
    p.add_argument("--experiment-id", default=DEFAULT_EXPERIMENT)
    p.add_argument("--rate-mbps", type=float, default=DEFAULT_RATE_MBPS)
    p.add_argument("--duration", type=int, default=60)
    p.add_argument("--pre", type=int, default=15)
    p.add_argument("--post", type=int, default=15)
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--src-node", default="AlpineLinux-1")
    p.add_argument("--dst-node", default="AlpineLinux-2")
    p.add_argument("--src-container")
    p.add_argument("--dst-container")
    p.add_argument("--dst-ip")
    p.add_argument("--out-dir", default="datasets")
    p.add_argument("--max-loadavg", type=float, default=6.0)
    p.add_argument("--confirm", action="store_true",
                   help="run için zorunlu")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "plan":
            # Ağa/Docker'a hiç dokunmadan şablonu yazdır
            cfg = Config(args.src_container or "GNS3.AlpineLinux-1.PROJE",
                         args.dst_container or "GNS3.AlpineLinux-2.PROJE",
                         args.dst_ip or "10.0.0.102",
                         experiment_id=args.experiment_id,
                         rate_mbps=args.rate_mbps, duration_sec=args.duration,
                         pre_sec=args.pre, post_sec=args.post, port=args.port,
                         out_dir=args.out_dir)
            print(cfg.plan_text())
            return 0
        if args.cmd == "run" and not args.confirm:
            print("run için --confirm gerekir", file=sys.stderr)
            return 2
        cfg = build_config(args)
        exp = LoadExperiment(cfg)
        if args.cmd == "preflight":
            res = exp.preflight()
            for st, msg in res:
                print("%-4s %s" % (st, msg))
            return 1 if any(s == FAIL for s, _ in res) else 0

        def _stop(signum, frame):
            exp.stop_requested = True
        signal.signal(signal.SIGINT, _stop)
        signal.signal(signal.SIGTERM, _stop)
        s = exp.run()
        print(format_report(s))
        return 1 if s.get("aborted") else 0
    except (ValueError, OSError) as exc:
        print("HATA: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
