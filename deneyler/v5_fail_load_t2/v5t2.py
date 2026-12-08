#!/usr/bin/env python3
"""v5_fail_load_t2 — yük altında FAILURE deneyi için yardımcı araç (YALNIZCA standart kütüphane).

Bu araç deneyi KENDİ BAŞINA yürütmez: GNS3'e, Docker'a (docker exec yalnız önkontrolde/ping için, betik tarafından),
Controller'a dokunmaz; yalnızca kimlik/kayıt/doğrulama yapar. Suspend/Resume zamanlarını operatörün ENTER'a bastığı
GERÇEK anda kaydeder; hiçbir zaman sonradan üretilmez/tahmin edilmez.

Alt komutlar (hepsi proje kökünden bağımsız çalışır):
  new [--yeni]        yeni deney kimliği + kayıt klasörü + Controller ortam dosyası (runtime/v5_fail_load_t2.*)
  id                  oturum kimliğini basar (boş/bozuksa HATA ile çıkar)
  cmd client|server|ping   deneyde kullanılan komutların TEK kaynağı
  preflight [--no-ai] deney öncesi doğrulama (4 switch, 4 bağlantı, 2 host, ping, Controller, ham kayıtlar)
  watch               Terminal-1 arka planı: beklenmeyen topoloji çöküşünü izler, deneyi karantinaya alır
  terminal2           Terminal-2: ENTER ile Suspend/Resume işaretleri (gerçek an), geri sayım
  record-traffic      traffic_v5t2.json (komut metinleri + gerçek alıcı bayt sayısı)
  finalize-record     ping-ingest/attach/slice/topology/finalize (var olanı atlar)
  analyze             otomatik doğrulama + güvenilir FAILURE pencereleri + (varsa) ayrı aday dosyası
"""
import argparse
import csv
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from utils import experiment_record as ER          # noqa: E402
from utils import dataset_labels as DL             # noqa: E402

PREFIX = "v5_fail_load_t2"
SESSION_FILE = os.path.join(ROOT, "runtime", PREFIX + ".session")
ENV_FILE = os.path.join(ROOT, "runtime", PREFIX + ".controller_env.sh")
EXP_ROOT = os.path.join(ROOT, "datasets", "manual_runs")
CAND_ROOT = os.path.join(ROOT, "datasets", "stage10_v5_candidate")      # ayrı aday dosyaları (579 gözlemli set DEĞİŞMEZ)

# ---- zaman çizelgesi (ping_start'a göre, sn)
PING_COUNT = 270
LOAD_START_AFTER_PING = 10
LOAD_SECONDS = 220
SUSPEND_AT = 30            # ping≈30'da Suspend
DOWN_HOLD = 30             # suspend_after'dan 30 sn sonra Resume
LABEL_MARGIN = 3.0         # etiket aralığı: [suspend_after+3, resume_before-3]
MIN_PORTS = 50
FROZEN_RX_PPS = 0.5
TARGET_IP, TARGET_PORT = "10.0.0.102", 5001
RX_FILE_IN_CONTAINER = "/tmp/v5t2_received_bytes.txt"
STABLE_SECS = 120          # deney öncesi kesintisiz sağlıklı ağ süresi (eski olaylar silinmez; yalnız bu pencere değerlendirilir)
BAD_EVENTS = ("LINK_DOWN", "LINK_FAILURE", "SWITCH_REMOVED", "TOPO_LINK_REMOVED")
BASELINE_FILE = "baseline.json"
RUN_FILE = "run_state.json"            # claimed -> running -> completed -> finalized  (| aborted | finalize_failed); kimlik tek kullanımlık
STALL_GAP_S = 7.5                      # 5 sn'lik toplama örneği arasında bundan büyük boşluk = duraksama

# ---- statik topoloji (ml/topology_v4.json ile aynı; testle doğrulanır). Kısa kimlik = dpid'in son 4 hanesi.
SWITCHES = {"ae4b", "8f46", "c544", "3841"}
LINKS = {frozenset({("8f46", 4), ("ae4b", 6)}), frozenset({("ae4b", 7), ("c544", 6)}),
         frozenset({("3841", 4), ("8f46", 17)}), frozenset({("3841", 6), ("c544", 7)})}
CUT = frozenset({("8f46", 17), ("3841", 4)})                          # OVS-1 eth1 <-> OVS-2 eth0
HOSTS = {"02:42:8b:a9:fa:00": ("3841", 18), "02:42:ac:52:ee:00": ("8f46", 18)}
HOST_PORT = ("3841", 18)                                               # alıcı host'a bakan switch portu (tx_bytes çapraz kontrol)


def cmd_text(which):
    return {
        "client": "timeout %d sh -c 'while :; do head -c 25000 /dev/zero; sleep 0.1; done' | nc -w 5 %s %d"
                  % (LOAD_SECONDS, TARGET_IP, TARGET_PORT),
        "server": "timeout %d nc -l -p %d | wc -c > %s" % (PING_COUNT, TARGET_PORT, RX_FILE_IN_CONTAINER),
        "ping": "ping -i 1 -c %d %s" % (PING_COUNT, TARGET_IP),
    }[which]


def sfx(dpid):
    return str(dpid)[-4:].lower() if not isinstance(dpid, int) else ("%016x" % dpid)[-4:]


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def die(msg, code=2):
    sys.stderr.write("HATA: %s\n" % msg)
    raise SystemExit(code)


# ------------------------------------------------------------------ kimlik (boş kalamaz)
def valid_id(exp_id):
    return bool(isinstance(exp_id, str) and ER.ID_RE.match(exp_id) and exp_id.startswith(PREFIX))


def get_id(session_file=None, exp_root=None, environ=None):
    """Oturum dosyasından kimliği okur. Yok/boş/bozuk/kayıt klasörü yoksa SystemExit. Ortamda V5T2_ID varsa ve farklıysa reddeder."""
    env = os.environ if environ is None else environ
    sf = session_file or SESSION_FILE
    try:
        exp_id = open(sf, encoding="utf-8").read().strip()
    except OSError:
        die("oturum dosyası yok (%s). Önce: deneyler/v5_fail_load_t2/01_hazirla.sh" % sf)
    if not valid_id(exp_id):
        die("oturum dosyasındaki kimlik geçersiz/boş: %r" % exp_id)
    if env.get("V5T2_ID") and env["V5T2_ID"] != exp_id:
        die("ortamdaki V5T2_ID=%r oturum kimliğiyle (%r) çelişiyor; ortam değişkenini silin (unset V5T2_ID)" % (env["V5T2_ID"], exp_id))
    if not os.path.isdir(os.path.join(exp_root or EXP_ROOT, exp_id)):
        die("kayıt klasörü yok: %s" % os.path.join(exp_root or EXP_ROOT, exp_id))
    return exp_id


def controller_env_lines(exp_id, exp_root=None, metric_log="full"):
    """Controller'ın GERÇEKTEN okuduğu SDN_* değişkenleri (kaynak: experiment_record.controller_env + dataset_collector/
    event_journal/link_telemetry/ai_bridge/monitoring_agent from_env)."""
    pairs = list(ER.controller_env(exp_id, root=exp_root or EXP_ROOT))
    pairs += [("SDN_AI_AGENT", "shadow"), ("SDN_METRIC_LOG", metric_log)]
    return pairs


def cmd_new(session_file=None, env_file=None, exp_root=None, force_new=False, metric_log="full", stamp=None):
    sf, ef, er = session_file or SESSION_FILE, env_file or ENV_FILE, exp_root or EXP_ROOT
    if os.path.exists(sf) and not force_new:
        old = open(sf, encoding="utf-8").read().strip()
        die("zaten bir oturum var: %r. Aynı oturumla devam edin ya da bilerek yeni açın: 01_hazirla.sh --yeni" % old)
    if os.path.exists(sf) and force_new:
        old = open(sf, encoding="utf-8").read().strip()
        od = os.path.join(er, old)
        if os.path.isdir(od):
            rs, mk = read_run(od), read_marks(od)
            closed = os.path.exists(os.path.join(od, "QUARANTINE.json")) or (rs and rs.get("state") in ("finalized", "aborted", "finalize_failed")) \
                or (not rs and not mk)
            if not closed:
                die("önceki deney %r kapatılmamış (durum=%s, işaret=%d). Önce 05_sonuc.sh ile tamamlayın ya da QUARANTINE.json ile kapatın; "
                    "yarım/çalışan deneyin üzerine yeni kimlik açılmaz." % (old, (rs or {}).get("state"), len(mk)))
    exp_id = "%s_%s" % (PREFIX, stamp or now().strftime("%Y%m%dT%H%M%SZ"))
    if not valid_id(exp_id):
        die("üretilen kimlik geçersiz: %r" % exp_id)
    params = {"link": "a6e4:17-ee18:4 (OVS-1<->OVS-2)", "probe": "1pps", "ping_count": str(PING_COUNT), "load_s": str(LOAD_SECONDS),
              "load_start_after_ping_s": str(LOAD_START_AFTER_PING), "suspend_at_ping_s": str(SUSPEND_AT), "down_hold_s": str(DOWN_HOLD),
              "load_cmd_client": cmd_text("client"), "load_cmd_server": cmd_text("server"), "metric_log": metric_log}
    ER.cmd_init(exp_id, "FAILURE", params, root=er)
    os.makedirs(os.path.dirname(sf), exist_ok=True)
    tmp = sf + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(exp_id + "\n")
    os.replace(tmp, sf)
    with open(ef, "w", encoding="utf-8") as f:
        f.write("# %s — Controller ortamı (kaynak: utils/experiment_record.controller_env + from_env okuyucuları)\n" % exp_id)
        for k, v in controller_env_lines(exp_id, er, metric_log):
            f.write("export %s='%s'\n" % (k, v))
        f.write("export SDN_AI_LOG='%s'     # AI Agent terminalinde de aynı değer kullanılmalı\n" % ai_log_path(exp_id))
    return exp_id


def ai_log_path(exp_id, root=None):
    return os.path.join(root or ROOT, "logs", "ai_predictions_v4_%s.jsonl" % exp_id)


# ------------------------------------------------------------------ yardımcı okuyucular
def read_jsonl(path):
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for ln in f:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def read_run(exp_dir):
    try:
        return json.load(open(os.path.join(exp_dir, RUN_FILE), encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_run(exp_dir, **kw):
    cur = read_run(exp_dir) or {}
    hist = cur.get("history") or []
    if "state" in kw and kw["state"] != cur.get("state"):
        hist.append({"state": kw["state"], "utc": ER.iso(now())})
    cur.update(kw)
    cur["history"] = hist
    cur["updated_utc"] = ER.iso(now())
    tmp = os.path.join(exp_dir, RUN_FILE + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cur, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(exp_dir, RUN_FILE))
    return cur


_RUN_FROM = {"running": ("claimed",), "completed": ("running",), "aborted": ("claimed", "running"),
             "finalized": ("completed", "finalize_failed"), "finalize_failed": ("completed", "finalize_failed")}


def cmd_run_state(exp_id, new, exp_root=None, **info):
    """Çalıştırma durumu geçişi (yalnız izin verilen sıra). Kimlik bir kez 'claimed' olunca yeniden kullanılamaz."""
    d = os.path.join(exp_root or EXP_ROOT, exp_id)
    cur = read_run(d)
    if new not in _RUN_FROM:
        die("bilinmeyen durum: %s" % new)
    if not cur:
        die("run_state.json yok (baseline/claim yapılmamış): %s durumuna geçilemez" % new)
    if cur.get("state") not in _RUN_FROM[new]:
        die("geçersiz geçiş: %s -> %s" % (cur.get("state"), new))
    info = {k: v for k, v in info.items() if v is not None}
    return write_run(d, state=new, **info)


def read_marks(exp_dir):
    return [m for m in read_jsonl(os.path.join(exp_dir, "marks.jsonl"))]


def mark_times(exp_dir):
    return {m["event"]: ER.parse_iso(m["t_utc"]) for m in read_marks(exp_dir) if m["event"] != "note"}


def link_of(e):
    """LINK_* / TOPO_LINK_* olayından bağlantı kimliği (kısa dpid+port çifti kümesi) ya da None."""
    try:
        if e.get("src_port") is None or e.get("dst_port") is None:
            return None
        return frozenset({(sfx(e["src_dpid"]), int(e["src_port"])), (sfx(e["dst_dpid"]), int(e["dst_port"]))})
    except (KeyError, TypeError, ValueError):
        return None


def count_lines(path):
    try:
        with open(path, "rb") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


# ------------------------------------------------------------------ ÖNKONTROL
class Check(object):
    def __init__(self):
        self.items = []

    def add(self, name, ok, detail="", warn=False):
        self.items.append((name, "PASS" if ok else ("WARN" if warn else "FAIL"), detail))
        return ok

    @property
    def failed(self):
        return [i for i in self.items if i[1] == "FAIL"]


def sh(cmd, timeout=15):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as ex:                           # noqa: BLE001
        return 99, str(ex)


def find_container(role, runner=sh, environ=None):
    """GNS3 Alpine container adı: A1/A2 ortamdan; yoksa `docker ps` içinde AlpineLinux-<n> (tam bir tane olmalı)."""
    env = os.environ if environ is None else environ
    if env.get("A%d" % role):
        return env["A%d" % role]
    rc, out = runner(["docker", "ps", "--format", "{{.Names}}"])
    names = [n for n in out.split() if re.search(r"AlpineLinux-%d(\.|$)" % role, n)]
    return names[0] if rc == 0 and len(names) == 1 else None


def preflight(exp_id, exp_root=None, raw_dir=None, state_path=None, proc="/proc", runner=sh, sleep=time.sleep,
              wall=time.time, no_ai=False, ai_log=None, environ=None, grow_wait=7.0):
    """Deney öncesi doğrulama. Yalnızca OKUR (ve 3 paketlik ping + `docker exec` ile araç/dinleyici denetimi yapar)."""
    er = exp_root or EXP_ROOT
    raw = raw_dir or os.path.join(er, "_raw")
    sp = state_path or os.path.join(ROOT, "runtime", "state.json")
    d = os.path.join(er, exp_id)
    c = Check()
    # --- kayıt / kimlik
    c.add("kimlik", valid_id(exp_id) and os.path.isdir(d), exp_id)
    c.add("işaret dosyası boş (yeni deney)", not read_marks(d), "daha önce işaret yazılmış deney yeniden kullanılamaz")
    used = [n for n in (RUN_FILE, BASELINE_FILE, "manifest.json", "QUARANTINE.json") if os.path.exists(os.path.join(d, n))]
    c.add("kimlik ilk kez kullanılıyor (run_state/baseline/manifest/QUARANTINE yok)", not used,
          ("kullanılmış: %s — yeni kimlik: 01_hazirla.sh --yeni" % used) if used else "temiz")
    stop = "/tmp/%s.STOP" % exp_id
    c.add("STOP dosyası yok", not os.path.exists(stop), stop)
    # --- Controller
    res = ER.cmd_check_controller(expect_id=exp_id, proc=proc)
    c.add("tek Controller süreci", len(res) == 1, "bulunan: %d" % len(res))
    envs = {}
    if len(res) == 1:
        envs = res[0]["sdn_env"]
        c.add("Controller ortamı (kimlik/CSV/olay/telemetri/STOP)", not res[0]["issues"], "; ".join(res[0]["issues"]) or "tamam")
        c.add("SDN_AI_AGENT=shadow", envs.get("SDN_AI_AGENT") == "shadow", str(envs.get("SDN_AI_AGENT")), warn=no_ai)
        want = dict(ER.controller_env(exp_id, root=er))
        for k in ("SDN_DATASET_PATH", "SDN_EVENT_LOG_PATH", "SDN_LINK_TELEMETRY_PATH", "SDN_DATASET_STOP_FILE"):
            c.add("Controller %s = deney dosyası yolu" % k, envs.get(k) == want.get(k), "controller=%s beklenen=%s" % (envs.get(k), want.get(k)))
        c.add("SDN_METRIC_LOG kaydı", True, "mod=%s (ayarsız=full)" % (envs.get("SDN_METRIC_LOG") or "full"))
    # --- durum
    try:
        st = json.load(open(sp, encoding="utf-8"))
    except (OSError, ValueError):
        st = None
    if not c.add("runtime/state.json okunabilir", st is not None, sp):
        return c
    age = wall() - float(st.get("timestamp", 0))
    c.add("state.json taze (<10 sn)", age < 10, "yaş %.1f sn" % age)
    ctl = st.get("controller") or {}
    c.add("Controller ONLINE", ctl.get("status") == "ONLINE", str(ctl.get("status")))
    if len(res) == 1:
        c.add("state.json pid = süreç pid", ctl.get("pid") == res[0]["pid"], "%s vs %s" % (ctl.get("pid"), res[0]["pid"]))
    c.add("Controller ≥90 sn çalışıyor", (ctl.get("uptime_sec") or 0) >= 90, "uptime %.0f sn" % (ctl.get("uptime_sec") or 0))
    sws = st.get("switches") or []
    got_sw = {sfx(s["dpid"]) for s in sws if s.get("connected")}
    c.add("4 switch bağlı", got_sw == SWITCHES and len(sws) == 4, "bağlı: %s" % sorted(got_sw))
    c.add("switch sağlığı HEALTHY", all(s.get("health") == "HEALTHY" for s in sws) and bool(sws),
          ",".join("%s=%s" % (sfx(s["dpid"]), s.get("health")) for s in sws))
    links = st.get("links") or []
    got_links = {frozenset({(sfx(l["a"]), l["a_port"]), (sfx(l["b"]), l["b_port"])}) for l in links}
    c.add("4 bağlantı, hepsi UP, statik topolojiyle aynı", got_links == LINKS and len(links) == 4 and
          all(l.get("status") == "UP" for l in links), "%d bağlantı: %s" % (len(links), ",".join(sorted(l.get("status", "?") for l in links))))
    c.add("kesilecek bağlantı (OVS-1↔OVS-2) UP", CUT in got_links and any(
        frozenset({(sfx(l["a"]), l["a_port"]), (sfx(l["b"]), l["b_port"])}) == CUT and l.get("status") == "UP" for l in links),
          "8f46:17↔3841:4")
    c.add("failed_links boş", not st.get("failed_links"), str(st.get("failed_links")))
    # --- host kapsülleri + ping (host öğrenimi ping ile oluşur)
    a1, a2 = find_container(1, runner, environ), find_container(2, runner, environ)
    c.add("container A1/A2 bulundu", bool(a1 and a2), "A1=%s A2=%s (ortamdan A1/A2 verilebilir)" % (a1, a2))
    if a1 and a2:
        rc, out = runner(["docker", "exec", a1, "ping", "-c", "4", "-W", "2", TARGET_IP], 25)
        m = re.search(r"(\d+)% packet loss", out)
        c.add("ping A1→%s kayıpsız" % TARGET_IP, rc == 0 and bool(m) and m.group(1) == "0", (m.group(0) if m else out[-120:]))
        for nm, cn, tools in (("A1", a1, "nc timeout head sleep ping"), ("A2", a2, "nc timeout wc")):
            # BusyBox ash `command -v` yalnız İLK argümanı işler -> araç başına ayrı denetim (eksik araç FAIL kalır)
            script = 'for t in %s; do p=$(command -v "$t") && echo "$t=$p" || echo "$t=MISSING"; done' % tools
            rc, out = runner(["docker", "exec", cn, "sh", "-c", script], 10)
            got = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
            ok = rc == 0 and all(got.get(t, "MISSING") not in ("", "MISSING") for t in tools.split())
            c.add("%s araçları (%s)" % (nm, tools), ok, out.strip().replace("\n", " "))
        for nm, cn in (("A1", a1), ("A2", a2)):
            rc, out = runner(["docker", "exec", cn, "sh", "-c", "pidof nc ping || true"], 10)
            c.add("%s'de artık nc/ping süreci yok" % nm, out.strip() == "", out.strip())
        sleep(2.5)
        try:
            st2 = json.load(open(sp, encoding="utf-8"))
        except (OSError, ValueError):
            st2 = {}
        hs = {h["mac"]: (sfx(h["dpid"]), h["port"]) for h in ((st2.get("recovery") or {}).get("hosts") or [])}
        c.add("2 bilinen host (doğru switch/port)", hs == HOSTS, str(hs))
    # --- ham kayıtlar büyüyor mu
    pc = os.path.join(raw, exp_id + "_port.csv")
    ev = os.path.join(raw, exp_id + ".events.jsonl")
    lt = os.path.join(raw, exp_id + ".link_telemetry.jsonl")
    n0 = (count_lines(pc), count_lines(ev), count_lines(lt))
    ai_p = ai_log or ai_log_path(exp_id)
    a0 = os.path.getsize(ai_p) if os.path.exists(ai_p) else None
    sleep(grow_wait)
    n1 = (count_lines(pc), count_lines(ev), count_lines(lt))
    a1s = os.path.getsize(ai_p) if os.path.exists(ai_p) else None
    for nm, pth in (("port CSV", pc), ("olay günlüğü", ev), ("bağlantı telemetrisi", lt)):
        c.add("%s var ve yazılabilir" % nm, os.path.isfile(pth) and os.access(pth, os.W_OK) and os.access(os.path.dirname(pth), os.W_OK), pth)
    try:
        free = shutil.disk_usage(raw).free
        c.add("disk boşluğu ≥500 MB", free >= 500 * 2 ** 20, "%d MB" % (free // 2 ** 20))
    except OSError as ex:
        c.add("disk boşluğu ≥500 MB", False, str(ex))
    c.add("ham port CSV büyüyor (≥40 satır/%gsn)" % grow_wait, n1[0] - n0[0] >= 40, "%d → %d" % (n0[0], n1[0]))
    c.add("bağlantı telemetrisi büyüyor", n1[2] - n0[2] >= 4, "%d → %d" % (n0[2], n1[2]))
    sess = os.path.join(raw, exp_id + "_port.csv.session.json")
    try:
        sj = json.load(open(sess, encoding="utf-8"))
    except (OSError, ValueError):
        sj = {}
    c.add("collector oturumu running + kimlik", sj.get("state") == "running" and sj.get("experiment_id") == exp_id,
          "%s / %s" % (sj.get("state"), sj.get("experiment_id")))
    events = read_jsonl(ev)
    c.add("olay günlüğü JOURNAL_START + kimlik", any(e.get("event") == "JOURNAL_START" for e in events) and
          {e.get("experiment_id") for e in events} == {exp_id}, "%d olay" % len(events))
    snaps = [e for e in events if e.get("event") == "TOPOLOGY_SNAPSHOT"]
    last = snaps[-1]["detail"] if snaps else {}
    c.add("son TOPOLOGY_SNAPSHOT: 4 switch, 4 bağlantı", last.get("switch_count") == 4 and last.get("link_count") == 4, str((last.get("switch_count"), last.get("link_count"))))
    tnow = wall()
    old_bad = [e for e in events if e.get("event") in BAD_EVENTS]
    c.add("eski LINK_DOWN/FAILURE kayıtları (bilgi; silinmez, engellemez)", True, "%d eski olay (son %s)" % (
        len(old_bad), ER.iso(datetime.datetime.fromtimestamp(max(e["t_epoch"] for e in old_bad), datetime.timezone.utc)) if old_bad else "-"), warn=bool(old_bad))
    recent_bad = [e for e in events if e.get("event") in BAD_EVENTS + ("LINK_UP",) and e.get("t_epoch", 0) >= tnow - STABLE_SECS]
    c.add("son %d sn'de yeni LINK_DOWN/FAILURE/LINK_UP olayı yok" % STABLE_SECS, not recent_bad,
          "%d olay: %s" % (len(recent_bad), sorted({(e.get("event"), round(tnow - e["t_epoch"])) for e in recent_bad})) if recent_bad else "kesintisiz")
    ok_t, det_t = telemetry_stable(lt, tnow, STABLE_SECS)
    c.add("son %d sn bağlantı telemetrisi kesintisiz, 4 bağlantı up" % STABLE_SECS, ok_t, det_t)
    snap_win = [e for e in snaps if e.get("t_epoch", 0) >= tnow - STABLE_SECS]
    c.add("son %d sn TOPOLOGY_SNAPSHOT'ların tümü 4 switch/4 bağlantı" % STABLE_SECS,
          bool(snap_win) and all((e.get("detail") or {}).get("switch_count") == 4 and (e.get("detail") or {}).get("link_count") == 4 for e in snap_win),
          "%d anlık görüntü" % len(snap_win))
    last_ev = max((e.get("t_epoch", 0) for e in events), default=0)
    c.add("olay günlüğü güncel (son olay ≤180 sn; periyodik anlık görüntü ≈60 sn)", tnow - last_ev <= 180, "son olay %.0f sn önce" % (tnow - last_ev))
    # --- AI Agent ortamı (AI günlüğü yolu deney kimliğiyle eşleşmeli)
    agents = []
    for pid in sorted(x for x in os.listdir(proc) if x.isdigit()):
        try:
            cmd = open(os.path.join(proc, pid, "cmdline"), "rb").read().replace(b"\0", b" ").decode(errors="replace")
            if "run_ai_agent" not in cmd or "pgrep" in cmd:
                continue
            env = dict(kv.split("=", 1) for kv in open(os.path.join(proc, pid, "environ"), "rb").read().decode(errors="replace").split("\0") if "=" in kv)
        except OSError:
            continue
        agents.append(env.get("SDN_AI_LOG"))
    c.add("CatBoost Agent süreci var ve SDN_AI_LOG = beklenen yol", len(agents) == 1 and agents[0] == ai_p,
          "agent sayısı %d, SDN_AI_LOG=%s, beklenen=%s" % (len(agents), agents, ai_p), warn=no_ai)
    # --- AI
    if no_ai:
        c.add("CatBoost SHADOW günlüğü", True, "--no-ai: atlandı", warn=True)
    else:
        c.add("AI günlüğü var ve büyüyor", a0 is not None and a1s is not None and a1s > a0, "%s → %s bayt (%s)" % (a0, a1s, ai_p))
    return c


def telemetry_stable(path, tnow, secs, max_gap=15.0):
    """Son `secs` sn: 4 bağlantının her biri için kayıt var, aralıklar ≤max_gap, hepsi topology_state=up, son kayıt taze."""
    per = {}
    for e in read_jsonl(path):
        if e.get("kind") == "LINK" and e.get("t_epoch", 0) >= tnow - secs - max_gap:
            per.setdefault(e.get("link_id"), []).append((e["t_epoch"], e.get("topology_state")))
    if len(per) != 4:
        return False, "pencerede %d bağlantı telemetrisi (beklenen 4)" % len(per)
    probs = []
    for lid, rows in per.items():
        ts = sorted(t for t, _ in rows)
        if any(st != "up" for t, st in rows if t >= tnow - secs):
            probs.append("%s up değil" % lid)
        pts = [tnow - secs] + [t for t in ts if t >= tnow - secs] + [tnow]
        if ts[0] > tnow - secs + max_gap:
            probs.append("%s pencere başında kayıt yok" % lid)
        if tnow - ts[-1] > max_gap:
            probs.append("%s son kayıt %.0f sn önce" % (lid, tnow - ts[-1]))
        if max(b - a for a, b in zip(pts, pts[1:])) > max_gap and ts[0] <= tnow - secs + max_gap:
            probs.append("%s'de >%gsn boşluk" % (lid, max_gap))
    return not probs, "; ".join(probs) or "4 bağlantı up, boşluk ≤%gsn" % max_gap


def find_gaps(times, t0, t1, thr=STALL_GAP_S):
    ts = sorted(x for x in times if t0 <= x <= t1)
    return [(a, b - a) for a, b in zip(ts, ts[1:]) if b - a > thr]


def cmd_baseline(exp_id, exp_root=None, raw_dir=None, wall=time.time):
    """Önkontrol geçtikten sonra, exp_start'tan ÖNCE: olay dosyasının bayt/satır konumu + UTC başlangıç. Dosya DEĞİŞTİRİLMEZ.
    İşaret yazılmış deneyde yeniden yazılmaz."""
    er = exp_root or EXP_ROOT
    d = os.path.join(er, exp_id)
    raw = raw_dir or os.path.join(er, "_raw")
    ev = os.path.join(raw, exp_id + ".events.jsonl")
    out = os.path.join(d, BASELINE_FILE)
    if read_marks(d) or read_run(d) or os.path.exists(os.path.join(d, BASELINE_FILE)):
        die("bu deney kimliği daha önce başlatılmış/talep edilmiş (işaret/run_state/baseline var): yeniden kullanılamaz. Yeni kimlik: 01_hazirla.sh --yeni")
    size = os.path.getsize(ev) if os.path.exists(ev) else 0
    with open(ev, "rb") as f:
        data = f.read(size)
    cut = data.rfind(b"\n") + 1                                  # yalnız tamamlanmış satırlar
    t = wall()
    doc = {"experiment_id": exp_id, "events_file": ev, "events_offset_bytes": cut, "events_line_count": data[:cut].count(b"\n"),
           "start_utc": ER.iso(datetime.datetime.fromtimestamp(t, datetime.timezone.utc)), "start_epoch": t, "previous": []}
    with open(out, "x", encoding="utf-8") as f:                 # 'x': ikinci talep dosya düzeyinde de reddedilir
        json.dump(doc, f, ensure_ascii=False, indent=1)
    write_run(d, experiment_id=exp_id, state="claimed", claimed_utc=doc["start_utc"])
    return doc


def read_baseline(exp_dir):
    try:
        return json.load(open(os.path.join(exp_dir, BASELINE_FILE), encoding="utf-8"))
    except (OSError, ValueError):
        return None


def print_checks(c, out=sys.stdout):
    for name, st, det in c.items:
        out.write("  [%-4s] %s%s\n" % (st, name, (" — " + det) if det else ""))
    out.write("\nSONUÇ: %s\n" % ("HAZIR — deneyi başlatabilirsiniz" if not c.failed else "HAZIR DEĞİL — %d başarısız kontrol" % len(c.failed)))


# ------------------------------------------------------------------ İZLEYİCİ (otomatik karantina)
class Watcher(object):
    """events.jsonl (+link_telemetry) okur; beklenmeyen topoloji değişimini tespit eder. Yalnızca dosya okur/yazar."""

    def __init__(self, exp_id, exp_root=None, raw_dir=None, wall=time.time):
        self.id = exp_id
        self.er = exp_root or EXP_ROOT
        self.d = os.path.join(self.er, exp_id)
        raw = raw_dir or os.path.join(self.er, "_raw")
        self.ev_path = os.path.join(raw, exp_id + ".events.jsonl")
        self.lt_path = os.path.join(raw, exp_id + ".link_telemetry.jsonl")
        self.wall = wall
        bl = read_baseline(self.d)
        self.pos = int(bl["events_offset_bytes"]) if bl else 0       # baseline'dan önceki (eski) olaylar değerlendirilmez
        self.reason = None

    def quarantined(self):
        return os.path.exists(os.path.join(self.d, "QUARANTINE.json"))

    def _quarantine(self, reason, evidence):
        if self.reason:
            return
        self.reason = reason
        doc = {"experiment_id": self.id, "reason": reason, "detected_utc": ER.iso(now()), "evidence": evidence}
        with open(os.path.join(self.d, "QUARANTINE.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        try:
            ER.cmd_mark(self.id, "note", note="AUTO_QUARANTINE: " + reason, root=self.er)
        except ValueError:
            pass

    def poll(self):
        """Yeni olayları işler; karantina nedeni varsa döner."""
        marks = mark_times(self.d)
        sb = marks.get("suspend_before")
        ra = marks.get("resume_after")
        try:
            with open(self.ev_path, "rb") as f:
                f.seek(self.pos)
                raw = f.read()
            cut = raw.rfind(b"\n") + 1                    # yalnızca tamamlanmış satırlar
            chunk, self.pos = raw[:cut], self.pos + cut
        except OSError:
            chunk = b""
        for ln in chunk.decode("utf-8", "replace").splitlines():
            try:
                e = json.loads(ln)
            except ValueError:
                continue
            name, t = e.get("event"), e.get("t_epoch")
            if name in ("LINK_DOWN", "TOPO_LINK_REMOVED", "LINK_FAILURE"):
                lk = link_of(e)
                if lk != CUT:
                    self._quarantine("beklenmeyen bağlantı kaybı (kesilen bağlantı dışında): %s" % (sorted(lk) if lk else "?"), e)
                elif sb is None or t < sb.timestamp() - 1.0:
                    self._quarantine("kesilen bağlantı Suspend işaretinden ÖNCE düştü", e)
            elif name == "SWITCH_REMOVED":
                self._quarantine("switch kaldırıldı", e)
            elif name == "TOPOLOGY_SNAPSHOT":
                lc = (e.get("detail") or {}).get("link_count")
                if lc is not None and e["detail"].get("reason") != "start" and lc < 3:
                    self._quarantine("topoloji %s bağlantıya düştü (beklenen ≥3)" % lc, e)
                if ra is not None and t > ra.timestamp() + 90 and lc is not None and lc != 4:
                    self._quarantine("Resume'dan 90 sn sonra topoloji 4 bağlantıya dönmedi (%s)" % lc, e)
        # LLDP sessizliği (t1 ön belirtisi): kesilen bağlantı DIŞINDAKİ ≥2 bağlantıda yaş >10 sn
        try:
            with open(self.lt_path, "rb") as f:
                off = max(0, os.path.getsize(self.lt_path) - 6000)
                f.seek(off)
                tail = f.read().decode("utf-8", "replace").splitlines()[1 if off else 0:]
        except OSError:
            tail = []
        newest = {}
        for ln in tail:
            try:
                x = json.loads(ln)
            except ValueError:
                continue
            newest[x.get("link_id")] = x
        silent = []
        for lid, x in newest.items():
            ages = [v for v in (x.get("lldp_age_s") or {}).values() if v is not None]
            if ages and min(ages) > 10 and lid and x.get("t_epoch", 0) > self.wall() - 20:
                ids = re.findall(r"([0-9a-f]{16}):(\d+)", lid)
                key = frozenset((sfx(a), int(b)) for a, b in ids)
                if key != CUT:
                    silent.append(lid)
        if len(silent) >= 2:
            self._quarantine("LLDP sessizliği: ≥2 bağlantıda yaş >10 sn (t1 topoloji çöküşünün ön belirtisi)", {"links": silent})
        return self.reason


def run_watch(exp_id, interval=2.0):
    w = Watcher(exp_id)
    alerted = False
    while True:
        r = w.poll()
        if r and not alerted:
            alerted = True
            sys.stdout.write("\a\n" + "!" * 70 + "\n!!! DENEY KARANTİNAYA ALINDI: %s\n!!! Veri setine EKLENMEZ. Ping/yük sürebilir; deney bitince 05_sonuc.sh çalıştırın.\n" % r + "!" * 70 + "\n")
            sys.stdout.flush()
        time.sleep(interval)


# ------------------------------------------------------------------ TERMİNAL-2 (gerçek an işaretleri)
def flush_stdin():
    try:
        import termios
        termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except Exception:                                  # noqa: BLE001
        pass


def run_terminal2(exp_id, exp_root=None, inp=input, sleep=time.sleep, clock=now, out=sys.stdout):
    er = exp_root or EXP_ROOT
    d = os.path.join(er, exp_id)
    P = lambda s="": (out.write(s + "\n"), out.flush())
    P("Terminal-2 | deney: %s" % exp_id)
    # ping_start gerçek işaretini bekle (Terminal-1 yazar)
    while "ping_start" not in mark_times(d):
        out.write("\rTerminal-1'de 03_deney_terminal1.sh başlatılmasını bekliyorum (ping_start işareti yok)…   ")
        out.flush()
        sleep(0.5)
    ps = mark_times(d)["ping_start"]
    P("\nping_start = %s" % ER.iso(ps))
    # --- Suspend zamanı: ping≈SUSPEND_AT
    while True:
        el = (clock() - ps).total_seconds()
        if el >= SUSPEND_AT:
            break
        out.write("\rSuspend için kalan: %2d sn (ping≈%3d)    " % (SUSPEND_AT - el, el))
        out.flush()
        sleep(0.2)
    out.write("\a")
    P("\n\n>>> ŞİMDİ <<<  ping≈%d. Önce ENTER'a basın (suspend_before kaydedilir), SONRA GNS3'te OVS-1 ↔ OVS-2 bağlantısına Suspend uygulayın." % SUSPEND_AT)
    flush_stdin()
    inp("ENTER = suspend_before (Suspend'e BASMADAN hemen önce) > ")
    ER.cmd_mark(exp_id, "suspend_before", root=er)
    P("  suspend_before kaydedildi: %s" % ER.iso(mark_times(d)["suspend_before"]))
    P("Şimdi GNS3'te Suspend uygulayın. İşlem TAMAMEN bitince (bağlantı kesik görünce) ENTER.")
    flush_stdin()
    inp("ENTER = suspend_after (Suspend komutu döndükten SONRA) > ")
    ER.cmd_mark(exp_id, "suspend_after", root=er)
    sa = mark_times(d)["suspend_after"]
    P("  suspend_after kaydedildi: %s" % ER.iso(sa))
    P("Bağlantı %d sn kesik kalacak…" % DOWN_HOLD)
    while True:
        el = (clock() - sa).total_seconds()
        if el >= DOWN_HOLD:
            break
        out.write("\rResume için kalan: %2d sn   " % (DOWN_HOLD - el))
        out.flush()
        sleep(0.2)
    out.write("\a")
    P("\n\n>>> ŞİMDİ <<<  %d sn doldu. Önce ENTER (resume_before), SONRA GNS3'te aynı bağlantıya Resume." % DOWN_HOLD)
    flush_stdin()
    inp("ENTER = resume_before (Resume'e BASMADAN hemen önce) > ")
    ER.cmd_mark(exp_id, "resume_before", root=er)
    P("  resume_before kaydedildi: %s" % ER.iso(mark_times(d)["resume_before"]))
    P("Şimdi GNS3'te Resume uygulayın. İşlem bitince ENTER.")
    flush_stdin()
    inp("ENTER = resume_after (Resume komutu döndükten SONRA) > ")
    ER.cmd_mark(exp_id, "resume_after", root=er)
    P("  resume_after kaydedildi: %s" % ER.iso(mark_times(d)["resume_after"]))
    P("\nDört işaret kaydedildi. Terminal-1'in bitmesini bekleyin (≈ping 270). Sonra: deneyler/v5_fail_load_t2/05_sonuc.sh")
    if os.path.exists(os.path.join(d, "QUARANTINE.json")):
        P("!!! UYARI: deney otomatik KARANTİNAYA alınmış: %s" % open(os.path.join(d, "QUARANTINE.json")).read()[:300])
    return mark_times(d)


# ------------------------------------------------------------------ kayıt tamamlama
def read_first_int(path):
    try:
        m = re.search(r"\d+", open(path, encoding="utf-8", errors="replace").read())
        return int(m.group(0)) if m else None
    except OSError:
        return None


def record_traffic(exp_id, exp_root=None, rx_file=None, client_out=None):
    er = exp_root or EXP_ROOT
    d = os.path.join(er, exp_id)
    marks = mark_times(d)
    rx = read_first_int(rx_file or "/tmp/%s_received_bytes.txt" % exp_id)
    doc = {"experiment_id": exp_id, "generator": "nc", "protocol": "TCP", "command_client": cmd_text("client"),
           "command_server": cmd_text("server"), "src_host": "A1(h1)", "dst_host": "A2(h2)", "dst_ip": TARGET_IP, "dst_port": TARGET_PORT,
           "target_duration_s": LOAD_SECONDS, "nominal_rate_mbps": 2.0, "target_mode": "unbounded",
           "load_start_utc": ER.iso(marks["load_start"]) if "load_start" in marks else None,
           "load_end_utc": ER.iso(marks["load_end"]) if "load_end" in marks else None,
           "bytes_received": rx, "bytes_received_basis": "alıcı (A2) `nc -l | wc -c` — gerçek alınan bayt" if rx is not None else "ÖLÇÜLEMEDİ",
           "bytes_sent": None, "bytes_sent_basis": "ölçülmedi (gönderici sayacı yok; yalnız switch sayaçlarıyla çapraz kontrol)"}
    with open(os.path.join(d, "traffic_v5t2.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    return doc


def finalize_gate(exp_id, er, raw, tmp):
    """finalize'dan ÖNCE: deney gerçekten bitmiş mi, kaynak dosyalar eksiksiz mi? Eksik varsa hiçbir şey yazılmaz."""
    d = os.path.join(er, exp_id)
    why = []
    rs = read_run(d)
    if not rs:
        why.append("run_state.json yok: deney 03_deney_terminal1.sh ile başlatılıp bitirilmemiş (eski/yarım kayıt)")
    elif rs.get("state") not in ("completed", "finalize_failed"):
        why.append("deney durumu %r — 'completed' değil (Terminal-1 bitmedi, iptal edildi ya da zaten finalize edildi)" % rs.get("state"))
    marks = mark_times(d)
    need = list(ER.REQUIRED["FAILURE"]) + ["load_start", "load_end", "exp_end", "ping_end"]
    miss = sorted({m for m in need if m not in marks})
    if miss:
        why.append("eksik işaretler: %s" % miss)
    if not os.path.exists("/tmp/%s.STOP" % exp_id) and tmp == "/tmp":
        why.append("STOP dosyası yok: ham toplama durdurulmamış")
    if rs:
        for k in ("ping_rc", "client_rc", "server_rc"):
            if rs.get(k) is None:
                why.append("çıkış kodu kaydı yok: %s" % k)
    pf = os.path.join(tmp, "%s_ping.txt" % exp_id)
    try:
        ptxt = open(pf, encoding="utf-8", errors="replace").read()
    except OSError:
        ptxt = ""
    if "packets transmitted" not in ptxt:
        why.append("ping dosyası tamamlanmamış (özet satırı yok): %s" % pf)
    if read_first_int(os.path.join(tmp, "%s_received_bytes.txt" % exp_id)) is None:
        why.append("alıcı bayt dosyası yok/sayı içermiyor")
    for fn in ("%s_state_before.json", "%s_state_after.json"):
        if not os.path.exists(os.path.join(tmp, fn % exp_id)):
            why.append("eksik: %s" % (fn % exp_id))
    for sfxn in ("_port.csv", ".events.jsonl", ".link_telemetry.jsonl"):
        pth = os.path.join(raw, exp_id + sfxn)
        if not (os.path.exists(pth) and os.path.getsize(pth) > 0):
            why.append("ham dosya yok/boş: %s" % pth)
    return why


def finalize_record(exp_id, exp_root=None, raw_dir=None, tmp="/tmp", again=False):
    """Dönen liste: (adım, durum, ayrıntı). Başarı: tüm durumlar 'ok'/'zaten yapılmış'. Kapı reddederse HİÇBİR dosya yazılmaz."""
    er = exp_root or EXP_ROOT
    raw = raw_dir or os.path.join(er, "_raw")
    d = os.path.join(er, exp_id)
    log = []
    rs = read_run(d)
    if rs and rs.get("state") == "finalized":
        return [("finalize", "zaten yapılmış", "")]
    why = finalize_gate(exp_id, er, raw, tmp)
    if why:
        return [("kapı", "REDDEDİLDİ", w) for w in why]
    if rs.get("state") == "finalize_failed" and not again:
        return [("kapı", "REDDEDİLDİ", "önceki finalize başarısız; inceleyip --again ile yeniden deneyin")]

    def step(name, fn):
        try:
            fn()
            log.append((name, "ok", ""))
        except (ValueError, OSError, KeyError) as ex:
            log.append((name, "HATA", str(ex)))
    pf = os.path.join(tmp, "%s_ping.txt" % exp_id)
    if not os.path.exists(os.path.join(d, "ping.jsonl")):
        step("ping-ingest", lambda: ER.cmd_ping_ingest(exp_id, pf, root=er))
    if not os.path.exists(os.path.join(d, "traffic_v5t2.json")):
        step("record-traffic", lambda: record_traffic(exp_id, er, os.path.join(tmp, "%s_received_bytes.txt" % exp_id)))
    att = os.path.join(d, "attachments.json")
    have = set()
    if os.path.exists(att):
        have = {(a["kind"], os.path.basename(a["source"])) for a in json.load(open(att, encoding="utf-8"))}
    for kind, fn in (("traffic", "%s_traffic.txt"), ("receiver_bytes", "%s_received_bytes.txt"),
                     ("state_snapshot", "%s_state_before.json"), ("state_snapshot", "%s_state_after.json")):
        p = os.path.join(tmp, fn % exp_id)
        if os.path.exists(p) and (kind, os.path.basename(p)) not in have:
            step("attach " + kind, lambda p=p, kind=kind: ER.cmd_attach(exp_id, kind, p, root=er))
    pc, ev, lt = (os.path.join(raw, exp_id + s) for s in ("_port.csv", ".events.jsonl", ".link_telemetry.jsonl"))
    if not os.path.exists(os.path.join(d, "slice_info.json")):
        step("slice", lambda: ER.cmd_slice(exp_id, port_csv=pc, events=ev, link_telemetry=lt, root=er))
    step("topology", lambda: ER.cmd_topology(exp_id, root=er))
    if all(st == "ok" for _, st, _ in log):
        step("summarize", lambda: ER.cmd_summarize(exp_id, er))
    rec = {}
    try:
        rec = json.load(open(os.path.join(d, "record.json"), encoding="utf-8"))
    except (OSError, ValueError):
        pass
    gaps = [m for m in (rec.get("missing") or []) if m.startswith(("file:", "mark:"))] if rec else ["record.json yok"]
    if gaps:
        log.append(("kayıt bütünlüğü", "HATA", "record.json eksikler: %s" % gaps))
    if all(st == "ok" for _, st, _ in log):
        # durum, manifest'ten ÖNCE 'finalized' yazılır (manifest run_state.json'un son halini bağlar; verify --strict değişiklik görmez)
        write_run(d, state="finalized", finalized_utc=ER.iso(now()))
        step("finalize", lambda: ER.cmd_finalize(exp_id, root=er))
    if not all(st == "ok" for _, st, _ in log):
        write_run(d, state="finalize_failed", finalize_errors=[x for x in log if x[1] != "ok"])
    return log


def finalize_ok(log):
    return bool(log) and all(st in ("ok", "zaten yapılmış") for _, st, _ in log)


# ------------------------------------------------------------------ ANALİZ
def bucket_table(slice_csv):
    """bucket(epoch) -> {(sfx, port): son satır}"""
    out = {}
    with open(slice_csv, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                t = ER.parse_iso(r["timestamp_utc"]).timestamp()
                k = (sfx(r["dpid_hex"]), int(r["port_no"]))
            except (ValueError, KeyError):
                continue
            b = int(t // 5 * 5)
            cur = out.setdefault(b, {}).get(k)
            if cur is None or t >= cur["_t"]:
                r = dict(r)
                r["_t"] = t
                out[b][k] = r
    return out


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def isl_frozen(row_map):
    """Kesilen bağlantının İKİ ucunda rx_pps≈0 mi?"""
    vals = []
    for k in sorted(CUT):
        r = row_map.get(k)
        v = fnum(r.get("rx_pps")) if r else None
        if v is None:
            return None
        vals.append(v)
    return all(v <= FROZEN_RX_PPS for v in vals)


def classify_windows(marks, buckets, events, quarantined):
    """Her 5 sn penceresi için karar. Dönen: [dict(window_start, decision, reason, ports, isl_frozen)]"""
    lo = int(marks["exp_start"].timestamp() // 5 * 5)
    hi = int(marks["exp_end"].timestamp() // 5 * 5)
    sb, sa, rb, ra = (marks[k].timestamp() for k in ("suspend_before", "suspend_after", "resume_before", "resume_after"))
    a, b = sa + LABEL_MARGIN, rb - LABEL_MARGIN
    degr = [(e["t_epoch"], link_of(e) or (sfx(e.get("dpid", "")), e.get("port"))) for e in events if e.get("event") == "PORT_DEGRADED"]
    rows = []
    for w in range(lo, hi, 5):
        m = buckets.get(w, {})
        n = len(m)
        fr = isl_frozen(m) if m else None
        row = {"window_start_utc": ER.iso(datetime.datetime.fromtimestamp(w, datetime.timezone.utc)), "ports": n,
               "isl_rx_frozen": fr, "decision": "UNKNOWN", "reason": "", "in_label_interval": bool(w >= a and w + 5 <= b)}
        if quarantined:
            row["reason"] = "deney_karantinada"
        elif n < MIN_PORTS:
            row["reason"] = "olcum_eksik(<%d port)" % MIN_PORTS
        elif any(w <= t < w + 5 for t, _ in degr):
            row["reason"] = "PORT_DEGRADED_olayi_var"
        elif w >= a and w + 5 <= b:
            if fr:
                row["decision"], row["reason"] = "FAILURE", "operator_suspend/resume_araligi_icinde+ISL_rx_donmus"
            else:
                row["reason"] = "ISL_rx_donmadi" if fr is False else "ISL_ornegi_yok"
        elif (w + 5 > sb and w < a) or (w + 5 > b and w < ra + 5):
            row["reason"] = "gecis(suspend/resume_siniri)"
        else:
            row["reason"] = "etiketsiz_faz(yuk_veya_toparlanma)"
        rows.append(row)
    return rows


def runs_of_failure(rows):
    runs, cur = [], None
    for r in rows:
        w = ER.parse_iso(r["window_start_utc"]).timestamp()
        if r["decision"] == "FAILURE":
            if cur and w == cur[1]:
                cur[1] = w + 5
            else:
                cur = [w, w + 5]
                runs.append(cur)
        else:
            cur = None
    return runs


def catboost_summary(ai_path, rows, marks):
    preds = read_jsonl(ai_path)
    if not preds:
        return {"available": False, "reason": "AI günlüğü yok/boş: %s" % ai_path}
    pw = {int(ER.parse_iso(p["window_start_utc"]).timestamp()): p for p in preds}
    out = {"available": True, "windows_in_log": len(pw), "failure_windows": [], "false_failure_label_outside": 0,
           "missing_prediction_windows": 0, "late_emission_gt3s": 0}
    for r in rows:
        w = int(ER.parse_iso(r["window_start_utc"]).timestamp())
        p = pw.get(w)
        if p is None:
            out["missing_prediction_windows"] += 1
            continue
        if (p.get("emission_delay_s") or 0) > 3:
            out["late_emission_gt3s"] += 1
        pr = p.get("probabilities") or {}
        am = max(pr, key=pr.get) if pr else None
        if r.get("in_label_interval"):
            out["failure_windows"].append({"window": r["window_start_utc"], "status": p.get("status"), "argmax": am,
                                           "p_failure": round(pr.get("FAILURE", 0.0), 3), "label": p.get("predicted_label"),
                                           "rule_confirmed_failure": p.get("rule_confirmed_failure")})
        elif p.get("predicted_label") == "FAILURE" and not r["reason"].startswith("gecis"):
            out["false_failure_label_outside"] += 1
    fw = out["failure_windows"]
    out["failure_windows_n"] = len(fw)
    out["argmax_failure_n"] = sum(1 for x in fw if x["argmax"] == "FAILURE")
    out["label_failure_n"] = sum(1 for x in fw if x["label"] == "FAILURE")
    out["recognized_as_failure"] = bool(fw) and out["argmax_failure_n"] >= max(1, len(fw) // 2)
    # ilk FAILURE argmax / etiket (tüm günlükte, suspend_after sonrası)
    sa = marks["suspend_after"].timestamp()
    for key, test in (("first_argmax_failure_utc", lambda pr, p: pr and max(pr, key=pr.get) == "FAILURE"),
                      ("first_label_failure_utc", lambda pr, p: p.get("predicted_label") == "FAILURE")):
        hit = next((p for w, p in sorted(pw.items()) if w + 5 >= sa and test(p.get("probabilities") or {}, p)), None)
        out[key] = hit["window_start_utc"] if hit else None
        out[key.replace("_utc", "_after_suspend_after_s")] = (round(ER.parse_iso(hit["window_start_utc"]).timestamp() + 5 +
                                                                    (hit.get("emission_delay_s") or 0) - sa, 1) if hit else None)
    return out


def analyze(exp_id, exp_root=None, raw_dir=None, cand_root=None, ai_log=None, state_path=None, wall=time.time):
    er = exp_root or EXP_ROOT
    d = os.path.join(er, exp_id)
    rs = read_run(d)
    if not rs or rs.get("state") != "finalized":
        raise RuntimeError("analiz reddedildi: deney 'finalized' durumunda değil (durum=%s). Önce deney bitmeli ve 05_sonuc.sh finalize etmeli; "
                           "hiçbir aday/analiz dosyası yazılmadı." % (rs or {}).get("state"))
    out_dir = os.path.join(cand_root or CAND_ROOT, exp_id)
    os.makedirs(out_dir, exist_ok=True)
    items = []

    def add(name, ok, detail="", warn=False):
        items.append({"check": name, "status": "PASS" if ok else ("WARN" if warn else "FAIL"), "detail": detail})
        return ok
    marks_list = read_marks(d)
    marks = mark_times(d)
    need = list(ER.REQUIRED["FAILURE"]) + ["load_start", "load_end"]
    miss = [m for m in need if m not in marks]
    add("zorunlu işaretler (suspend/resume 4 + trafik başlangıç/bitiş)", not miss, "eksik: %s" % miss if miss else "tamam")
    add("işaretler gerçek anda kaydedildi (backfilled yok)", not any(m.get("backfilled") for m in marks_list),
        "backfilled: %s" % [m["event"] for m in marks_list if m.get("backfilled")])
    quarantine = os.path.exists(os.path.join(d, "QUARANTINE.json"))
    qdoc = json.load(open(os.path.join(d, "QUARANTINE.json"), encoding="utf-8")) if quarantine else None
    summary = {"experiment_id": exp_id, "analyzed_utc": ER.iso(now()), "checks": items}
    ev = read_jsonl(os.path.join(d, "events.jsonl"))
    _bl = read_baseline(d)
    if _bl:                                                      # yalnız baseline başlangıcından sonraki olaylar
        ev = [e for e in ev if e.get("t_epoch", 0) >= _bl["start_epoch"]]
    if miss:
        return finish(summary, items, out_dir, [], None, "QUARANTINE", ["zorunlu işaret eksik: %s" % miss], marks, exp_id)
    order_ok = marks["exp_start"] <= marks["ping_start"] <= marks["load_start"] <= marks["suspend_before"] <= marks["suspend_after"] \
        <= marks["resume_before"] <= marks["resume_after"] <= marks["load_end"] <= marks["ping_end"] <= marks["exp_end"]
    add("işaret sırası (exp_start<ping_start<load_start<suspend<resume<load_end<ping_end<exp_end)", order_ok)
    s_at = (marks["suspend_before"] - marks["ping_start"]).total_seconds()
    hold = (marks["resume_before"] - marks["suspend_after"]).total_seconds()
    add("Suspend ping≈30'da (28–40 sn)", 28 <= s_at <= 40, "ping_start+%.1f sn" % s_at, warn=True)
    add("Resume ≈30 sn sonra (29–40 sn)", 29 <= hold <= 40, "suspend_after→resume_before %.1f sn" % hold, warn=True)
    add("Suspend/Resume işlemleri kısa (<20 sn)", (marks["suspend_after"] - marks["suspend_before"]).total_seconds() < 20 and
        (marks["resume_after"] - marks["resume_before"]).total_seconds() < 20, "operatör gecikmesi büyükse sınırlar belirsizleşir", warn=True)
    # trafik
    dur = (marks["load_end"] - marks["load_start"]).total_seconds()
    add("TCP yükü ≥200 sn", dur >= 200, "%.1f sn" % dur)
    ping_sum = {}
    try:
        ping_sum = json.load(open(os.path.join(d, "ping_summary.json"), encoding="utf-8"))
    except (OSError, ValueError):
        pass
    pdur = (marks["ping_end"] - marks["ping_start"]).total_seconds()
    add("ping tüm deneyi kapsıyor (ping_start≤load_start, ping_end≥load_end+30)", marks["ping_start"] <= marks["load_start"] and
        (marks["ping_end"] - marks["load_end"]).total_seconds() >= 30, "ping %.0f sn, yük %.0f sn" % (pdur, dur))
    add("ping süreci çıkış kodu 0 (kaydedildi)", rs.get("ping_rc") == 0, "ping_rc=%s" % rs.get("ping_rc"))
    add("TCP alıcı (A2 nc|wc) çıkış kodu 0", rs.get("server_rc") == 0, "server_rc=%s" % rs.get("server_rc"))
    add("TCP gönderici (A1 nc) çıkış kodu 0", rs.get("client_rc") == 0, "client_rc=%s (timeout/SIGTERM sonrası sıfır dışı olabilir)" % rs.get("client_rc"), warn=True)
    add("ping özeti var", bool(ping_sum), "gönderilen %s alınan %s kayıp %%%s" % (ping_sum.get("sent"), ping_sum.get("received"), ping_sum.get("loss_pct")))
    if ping_sum:
        add("ping özet satırı tam ve gönderilen = %d" % PING_COUNT, bool(ping_sum.get("summary_line_present")) and ping_sum.get("sent") == PING_COUNT,
            "gönderilen %s, özet satırı %s" % (ping_sum.get("sent"), ping_sum.get("summary_line_present")))
        add("ping süresi ≤ %d+5 sn (uzamışsa duraksama şüphesi)" % PING_COUNT, pdur <= PING_COUNT + 5, "%.1f sn" % pdur, warn=True)
        add("ping sayısı ≈ süre (±5)", abs(ping_sum["sent"] - pdur) <= 5, "%s paket / %.0f sn" % (ping_sum["sent"], pdur), warn=True)
        add("FAILURE'da ping kaybı > 0 (aktif yol etkilendi)", ping_sum.get("loss_pct", 0) > 0, "kayıp %%%s" % ping_sum.get("loss_pct"), warn=True)
        add("ping kaybı <%30 (yük/arıza dışı sorun yok)", ping_sum.get("loss_pct", 100) < 30, "%%%s" % ping_sum.get("loss_pct"))
    tj = {}
    try:
        tj = json.load(open(os.path.join(d, "traffic_v5t2.json"), encoding="utf-8"))
    except (OSError, ValueError):
        pass
    rx = tj.get("bytes_received")
    add("alıcı bayt sayısı ölçüldü (A2 `wc -c`)", rx is not None and rx > 0, str(rx))
    pcs = os.path.join(d, "port_metrics_slice.csv")
    buckets = bucket_table(pcs) if os.path.exists(pcs) else {}
    add("ham port dilimi var", bool(buckets), pcs)
    if buckets:
        gaps = [(a, g) for a, g in find_gaps(list(buckets), marks["exp_start"].timestamp(), marks["exp_end"].timestamp())]
        crit0, crit1 = marks["suspend_before"].timestamp(), marks["resume_after"].timestamp() + 10
        crit = [(a, g) for a, g in gaps if a < crit1 and a + g > crit0]
        fmt = lambda L: "; ".join("exp_start+%.0fs (%.1f sn boşluk)" % (a - marks["exp_start"].timestamp(), g) for a, g in L) or "yok"
        add("toplama duraksaması (VM/süreç) kritik aralıkta yok", not crit, "kritik aralıkta: %s" % fmt(crit))
        add("toplama duraksaması (VM/süreç) raporu", not gaps, "deney boyunca >%gsn boşluk: %s (rapor edilir; kritik değilse kabul)" % (STALL_GAP_S, fmt(gaps)), warn=True)
    if rx and buckets and dur > 0:
        rate = rx * 8 / dur / 1e6
        add("alıcı hızı makul (1,0–2,3 Mbps; nominal 2,0)", 1.0 <= rate <= 2.3, "%.3f Mbps = %d bayt / %.0f sn" % (rate, rx, dur), warn=True)
        lo_b, hi_b = int(marks["load_start"].timestamp() // 5 * 5) + 5, int(marks["load_end"].timestamp() // 5 * 5)
        first, last = buckets.get(lo_b, {}).get(HOST_PORT), buckets.get(hi_b, {}).get(HOST_PORT)
        sw = None
        if first and last and fnum(first.get("tx_bytes")) is not None and fnum(last.get("tx_bytes")) is not None:
            sw = fnum(last["tx_bytes"]) - fnum(first["tx_bytes"])
            span = last["_t"] - first["_t"]
            rx_span = rx * span / dur            # alıcı baytı, örnekleme aralığına orantılanır (yaklaşık)
            ratio = sw / rx_span if rx_span else None
            tenfold = ratio is not None and (7 <= ratio <= 14 or 0.07 <= ratio <= 0.14)
            add("alıcı baytı ↔ switch sayacı (3841:18 tx_bytes) tutarlı [0,90–1,35]", ratio is not None and 0.90 <= ratio <= 1.35 and not tenfold,
                "switch %.0f bayt / alıcı(orantılı) %.0f = %.2f%s" % (sw, rx_span, ratio or 0, "  ← 10× tutarsızlık!" if tenfold else ""))
        else:
            add("alıcı baytı ↔ switch sayacı çapraz kontrol", False, "3841:18 tx_bytes örnekleri yok", warn=True)
    # olaylar
    def first_ev(name, cond=lambda e: True, after=None):
        for e in ev:
            if e.get("event") == name and cond(e) and (after is None or e["t_epoch"] >= after):
                return e
        return None
    sb, sa_, rb, ra = (marks[k].timestamp() for k in ("suspend_before", "suspend_after", "resume_before", "resume_after"))
    ld = first_ev("LINK_DOWN", lambda e: link_of(e) == CUT, sb - 1)
    lf = first_ev("LINK_FAILURE", lambda e: link_of(e) == CUT, sb - 1)
    pa = first_ev("PATH_ACTIVE", lambda e: link_of(e) == CUT, sb - 1)
    lu = first_ev("LINK_UP", lambda e: link_of(e) == CUT, rb - 1)
    fb = first_ev("FAILBACK_COMPLETE", lambda e: True, rb - 1)
    add("LINK_DOWN (OVS-1↔OVS-2) suspend sonrası", bool(ld), "%+.1f sn (suspend_after'a göre)" % (ld["t_epoch"] - sa_) if ld else "YOK")
    add("LINK_FAILURE", bool(lf), "%+.1f sn" % (lf["t_epoch"] - sa_) if lf else "YOK")
    add("PATH_ACTIVE (alternatif yol)", bool(pa), "%+.1f sn" % (pa["t_epoch"] - sa_) if pa else "YOK")
    add("LINK_UP resume sonrası", bool(lu), "%+.1f sn (resume_after'a göre)" % (lu["t_epoch"] - ra) if lu else "YOK")
    add("FAILBACK_COMPLETE", bool(fb), "%+.1f sn (resume_after'a göre)" % (fb["t_epoch"] - ra) if fb else "YOK")
    add("olay sırası DOWN≤FAILURE≤PATH_ACTIVE, UP≥resume, FAILBACK≥UP", bool(ld and lf and pa and lu and fb) and
        ld["t_epoch"] <= lf["t_epoch"] <= pa["t_epoch"] + 0.5 and lu["t_epoch"] >= rb - 1 and fb["t_epoch"] >= lu["t_epoch"], "")
    add("LINK_DOWN, arızanın etkili olduğunu gösteriyor (≤ resume_before)", bool(ld) and ld["t_epoch"] <= rb, "")
    unexpected = [e for e in ev if e.get("event") in ("LINK_DOWN", "LINK_FAILURE", "TOPO_LINK_REMOVED") and link_of(e) != CUT]
    add("beklenmeyen bağlantı kaybı yok (kesilen dışında)", not unexpected, "%d olay" % len(unexpected))
    snaps = [e for e in ev if e.get("event") == "TOPOLOGY_SNAPSHOT"]
    minlink = min([(e["detail"].get("link_count") if e["detail"].get("reason") != "start" else 4) for e in snaps] or [0])
    add("topoloji hiç <3 bağlantıya düşmedi", minlink >= 3, "en düşük bağlantı sayısı %s" % minlink)
    final_snap = [e for e in snaps if e["t_epoch"] > (fb["t_epoch"] if fb else ra)]
    add("failback sonrası topoloji 4 switch/4 bağlantı", bool(final_snap) and final_snap[-1]["detail"].get("link_count") == 4 and
        final_snap[-1]["detail"].get("switch_count") == 4, str((final_snap[-1]["detail"].get("switch_count"), final_snap[-1]["detail"].get("link_count"))) if final_snap else "snapshot yok")
    add("failback sonrası ek LINK_DOWN yok", not [e for e in ev if e.get("event") == "LINK_DOWN" and fb and e["t_epoch"] > fb["t_epoch"]], "")
    add("otomatik karantina tetiklenmedi", not quarantine, (qdoc or {}).get("reason", ""))
    # ham veri bütünlüğü
    try:
        vr = ER.verify(exp_id, strict=True, root=er, project_root=ROOT)
        verr = [i for i in vr["items"] if i["level"] == "ERROR"]
        add("verify --strict (bütünlük/manifest/kapsam)", vr["ok"], "; ".join("%s: %s" % (i["code"], i["msg"]) for i in verr) or "temiz")
    except (ValueError, OSError, KeyError) as ex:
        add("verify --strict", False, str(ex))
    # eksik pencereler + sınıflandırma
    rows = classify_windows(marks, buckets, ev, quarantine or bool(unexpected)) if buckets else []
    miss_w = [r for r in rows if r["reason"].startswith("olcum_eksik")]
    cover = 1 - (len(miss_w) / len(rows)) if rows else 0
    add("ölçüm penceresi kapsamı ≥%95 (≥50 port)", cover >= 0.95, "%.1f%%, eksik pencere %d" % (100 * cover, len(miss_w)))
    fail_rows = [r for r in rows if r["decision"] == "FAILURE"]
    add("güvenilir FAILURE penceresi ≥3", len(fail_rows) >= 3, "%d pencere" % len(fail_rows))
    cb = catboost_summary(ai_log or ai_log_path(exp_id), rows, marks) if rows else {"available": False}
    summary["catboost"] = cb
    hard = [i for i in items if i["status"] == "FAIL"]
    verdict = "CANDIDATE" if not hard else "QUARANTINE"
    return finish(summary, items, out_dir, rows, cb, verdict, [h["check"] + ": " + h["detail"] for h in hard], marks, exp_id)


def finish(summary, items, out_dir, rows, cb, verdict, reasons, marks, exp_id):
    runs = runs_of_failure(rows) if verdict == "CANDIDATE" else []
    if verdict != "CANDIDATE":                      # karantinada hiçbir pencere FAILURE olarak kalmaz
        for r in rows:
            r["decision"], r["reason"] = "UNKNOWN", ("karantina: " + r["reason"]).strip()
    summary.update({"verdict": verdict, "quarantine_reasons": reasons, "reliable_failure_windows": sum(1 for r in rows if r["decision"] == "FAILURE"),
                    "candidate_dir": out_dir, "existing_dataset_modified": False})
    annos = []
    for a, b in runs:
        iso = lambda t: ER.iso(datetime.datetime.fromtimestamp(t, datetime.timezone.utc))
        ann = {"experiment_id": exp_id, "start_utc": iso(a), "end_utc": iso(b), "label": "FAILURE", "evidence_type": "physical_link_down",
               "evidence_note": "GNS3 manuel Suspend/Resume; suspend_after=%s resume_before=%s (operatör ENTER kaydı, gerçek an); Controller LINK_DOWN/LINK_FAILURE/PATH_ACTIVE/LINK_UP/FAILBACK_COMPLETE olay günlüğünde; "
                                "ISL iki ucunda rx_pps≈0; etiket aralığı ±%gs paylı ve ≥%d port/pencere" % (
                                    ER.iso(marks["suspend_after"]), ER.iso(marks["resume_before"]), LABEL_MARGIN, MIN_PORTS)}
        DL.validate_annotation(ann)
        annos.append(ann)
    if rows:
        with open(os.path.join(out_dir, "windows.csv"), "w", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, fieldnames=["window_start_utc", "decision", "reason", "ports", "isl_rx_frozen"])
            wr.writeheader()
            for r in rows:
                wr.writerow({k: r[k] for k in wr.fieldnames})
    ann_path = os.path.join(out_dir, "annotations_v5_fail_load_t2.csv")
    if annos:
        with open(ann_path, "w", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, fieldnames=list(DL.ANNOTATION_COLUMNS), lineterminator="\n")
            wr.writeheader()
            wr.writerows(annos)
        summary["annotations_file"] = ann_path
    elif os.path.exists(ann_path):
        os.remove(ann_path)
    with open(os.path.join(out_dir, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1, default=str)
    if verdict != "CANDIDATE":
        with open(os.path.join(out_dir, "QUARANTINE_REASON.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(reasons) + "\n")
    return summary


def print_analysis(s, out=sys.stdout):
    for i in s["checks"]:
        out.write("  [%-4s] %s%s\n" % (i["status"], i["check"], (" — " + i["detail"]) if i["detail"] else ""))
    cb = s.get("catboost") or {}
    if cb.get("available"):
        out.write("\nCatBoost (güvenilir FAILURE pencerelerinde): %d pencere, argmax=FAILURE %d, etiket=FAILURE %d, tanıdı=%s; ilk argmax FAILURE suspend_after'dan %s sn sonra, "
                  "ilk FAILURE etiketi %s sn sonra; arıza dışı yanlış FAILURE etiketi %d; eksik tahmin penceresi %d\n" % (
                      cb["failure_windows_n"], cb["argmax_failure_n"], cb["label_failure_n"], cb["recognized_as_failure"],
                      cb.get("first_argmax_failure_after_suspend_after_s"), cb.get("first_label_failure_after_suspend_after_s"),
                      cb["false_failure_label_outside"], cb["missing_prediction_windows"]))
    elif cb:
        out.write("\nCatBoost: %s\n" % cb.get("reason", "veri yok"))
    out.write("\n=== HÜKÜM: %s | güvenilir FAILURE penceresi: %d | mevcut veri seti değişti mi: HAYIR ===\n" % (s["verdict"], s["reliable_failure_windows"]))
    if s["verdict"] != "CANDIDATE":
        out.write("KARANTİNA nedenleri:\n" + "\n".join("  - " + r for r in s["quarantine_reasons"]) + "\n")
    else:
        out.write("Aday dosyalar: %s\n" % s["candidate_dir"])


# ------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new"); p.add_argument("--yeni", action="store_true"); p.add_argument("--metric-log", default=os.environ.get("SDN_METRIC_LOG") or "full")
    sub.add_parser("id")
    p = sub.add_parser("cmd"); p.add_argument("which", choices=("client", "server", "ping"))
    p = sub.add_parser("preflight"); p.add_argument("--no-ai", action="store_true")
    sub.add_parser("watch")
    sub.add_parser("baseline")
    p = sub.add_parser("run-state"); p.add_argument("state")
    for k in ("ping-rc", "client-rc", "server-rc", "rx-read-rc"):
        p.add_argument("--" + k, type=int)
    sub.add_parser("terminal2")
    sub.add_parser("record-traffic")
    p = sub.add_parser("finalize-record"); p.add_argument("--again", action="store_true")
    sub.add_parser("analyze")
    a = ap.parse_args(argv)
    os.chdir(ROOT)
    if a.cmd == "new":
        exp_id = cmd_new(force_new=a.yeni, metric_log=a.metric_log)
        print(exp_id)
    elif a.cmd == "id":
        print(get_id())
    elif a.cmd == "cmd":
        print(cmd_text(a.which))
    elif a.cmd == "preflight":
        c = preflight(get_id(), no_ai=a.no_ai)
        print_checks(c)
        return 1 if c.failed else 0
    elif a.cmd == "run-state":
        cmd_run_state(get_id(), a.state, ping_rc=a.ping_rc, client_rc=a.client_rc, server_rc=a.server_rc, rx_read_rc=a.rx_read_rc)
        print("run_state -> %s" % a.state)
    elif a.cmd == "baseline":
        b = cmd_baseline(get_id())
        print("baseline: olay dosyası bayt=%d satır=%d, başlangıç %s" % (b["events_offset_bytes"], b["events_line_count"], b["start_utc"]))
    elif a.cmd == "watch":
        try:
            run_watch(get_id())
        except KeyboardInterrupt:
            return 0
    elif a.cmd == "terminal2":
        run_terminal2(get_id())
    elif a.cmd == "record-traffic":
        print(json.dumps(record_traffic(get_id()), ensure_ascii=False))
    elif a.cmd == "finalize-record":
        log = finalize_record(get_id(), again=a.again)
        for n, st, d in log:
            print("  %-16s %s %s" % (n, st, d))
        if not finalize_ok(log):
            print("\nFINALIZE YAPILMADI/BAŞARISIZ — analiz çalıştırılmaz. Deney bitmeden 05_sonuc.sh çalıştırmayın.")
            return 3
    elif a.cmd == "analyze":
        try:
            s = analyze(get_id())
        except RuntimeError as ex:
            print(ex)
            return 3
        print_analysis(s)
        return 0 if s["verdict"] == "CANDIDATE" else 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
