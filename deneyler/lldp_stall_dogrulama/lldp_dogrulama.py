#!/usr/bin/env python3
"""Kısa canlı doğrulama (≈1 dk): Controller duraksamasında sahte LINK_DOWN oluşuyor mu? Yalnızca standart kütüphane.
Veri setine / deney kayıtlarına DOKUNMAZ; olay günlüğünü yalnızca OKUR. GNS3'e dokunmaz.

  mark                      olay günlüğünün şu anki bayt konumunu kaydeder
  stall [--secs 12]         YALNIZ Controller sürecine SIGSTOP, süre sonunda SIGCONT (süreç duraksamasını taklit eder)
  check-stall               mark'tan sonraki olayları değerlendirir (DÜZELTME doğrulaması)
  pre                       (gerçek arıza testi) 4 switch / 4 bağlantı / 2 host / taze state doğrular, sonra mark yapar
  suspend-mark | resume-mark  Suspend / Resume'e BASMADAN hemen önce çalıştırın (gerçek an kaydedilir)
  check-real [--ping F --ping-count N]   gerçek arıza zinciri + sıra + zamanlama + ping sürekliliği + 4 bağlantı sonrası
  check-stall --file F --offset N   (çevrimdışı değerlendirme: kayıtlı dosya + bayt konumu)
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time

OFF = "/tmp/lldp_dogrulama.offset"
ST = "/tmp/lldp_dogrulama.json"           # {path, offset, suspend_epoch, resume_epoch}
STATE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "runtime", "state.json")
CUT = frozenset({("8f46", 17), ("3841", 4)})                     # OVS-1 eth1 <-> OVS-2 eth0
ORDER = ("LINK_DOWN", "LINK_FAILURE", "PATH_ACTIVE", "LINK_UP", "FAILBACK_COMPLETE")
BAD = ("LINK_DOWN", "LINK_FAILURE", "TOPO_LINK_REMOVED")


def controller():
    out = subprocess.run(["pgrep", "-f", "osken-manager.*sdn_controller"], capture_output=True, text=True).stdout.split()
    out = [p for p in out if int(p) != os.getpid()]
    if len(out) != 1:
        sys.exit("HATA: tek osken-manager süreci bulunamadı (%s)" % out)
    pid = int(out[0])
    env = dict(kv.split("=", 1) for kv in open("/proc/%d/environ" % pid, "rb").read().decode(errors="replace").split("\0") if "=" in kv)
    path = env.get("SDN_EVENT_LOG_PATH")
    if not path or not os.path.exists(path):
        sys.exit("HATA: Controller SDN_EVENT_LOG=1 ile başlatılmamış (olay günlüğü yok). Önce 01_hazirla ortamıyla başlatın.")
    return pid, path


def events_after(path, offset):
    with open(path, "rb") as f:
        f.seek(offset)
        data = f.read()
    data = data[:data.rfind(b"\n") + 1]
    out = []
    for ln in data.decode("utf-8", "replace").splitlines():
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def cnt(ev, name):
    return sum(1 for e in ev if e.get("event") == name)


def check_stall(ev):
    d = {n: cnt(ev, n) for n in ("CONTROLLER_STALL", "LINK_DELETE_DEFERRED", "LINK_STALL_SUPPRESSED", "LINK_DOWN", "LINK_FAILURE",
                                  "TOPO_LINK_REMOVED", "SWITCH_REMOVED", "NO_ALTERNATIVE_PATH")}
    print("olay sayıları:", d)
    if d["SWITCH_REMOVED"]:
        return "GEÇERSİZ", "Switch OpenFlow bağlantısı koptu (OVS inactivity probe); SIGSTOP süresini kısaltın (--secs 11) ve tekrarlayın"
    if d["CONTROLLER_STALL"] == 0 and d["LINK_DOWN"] > 0:
        return "HATA", "LINK_DOWN var ama duraksama algılanmadı: koruma devrede değil (Controller yeni kodla başlatılmamış olabilir)"
    if d["LINK_DOWN"] > 0:
        return "HATA", "duraksama sonrası LINK_DOWN üretildi (LLDP geri gelmedi mi ya da koruma çalışmadı)"
    if d["LINK_STALL_SUPPRESSED"] >= 1 and d["CONTROLLER_STALL"] >= 1:
        return "GEÇTİ", "duraksama algılandı; %d bağlantının sahte silinmesi LLDP ile doğrulanıp bastırıldı; LINK_DOWN/Recovery tetiklenmedi" % d["LINK_STALL_SUPPRESSED"]
    if d["LINK_DELETE_DEFERRED"] == 0 and d["CONTROLLER_STALL"] >= 1:
        return "BELİRSİZ", "duraksama algılandı ama LLDP zaman aşımı oluşmadı (süre kısa): --secs 13 ile tekrarlayın"
    return "BELİRSİZ", "yeterli olay yok"


def _sfx(d):
    return str(d)[-4:].lower()


def _link(e):
    return frozenset({(_sfx(e.get("src_dpid")), e.get("src_port")), (_sfx(e.get("dst_dpid")), e.get("dst_port"))})


def read_state(path=STATE):
    st = json.load(open(path))
    age = time.time() - os.path.getmtime(path)
    sw = sum(1 for x in st.get("switches", []) if x.get("connected"))
    up = sum(1 for l in st.get("links", []) if l.get("status") == "UP")
    hosts = len((st.get("recovery") or {}).get("hosts") or [])
    return {"switches": sw, "links": len(st.get("links", [])), "links_up": up, "hosts": hosts, "age_s": round(age, 1),
            "failed_links": len(st.get("failed_links") or [])}


def topo_ok(t):
    return t["switches"] == 4 and t["links"] == 4 and t["links_up"] == 4 and t["hosts"] == 2 and t["age_s"] < 10 and t["failed_links"] == 0


def parse_ping(path, count):
    seqs, summary = set(), None
    for ln in open(path, errors="replace"):
        if "bytes from" in ln and "seq=" in ln:
            seqs.add(int(ln.split("seq=")[1].split()[0]))
        if "packets transmitted" in ln:
            summary = ln.strip()
    miss = [i for i in range(count) if i not in seqs]
    run = best = 0
    for i in range(count):
        run = run + 1 if i not in seqs else 0
        best = max(best, run)
    return {"received": len(seqs), "missing": len(miss), "max_consecutive_loss": best, "tail_ok": all(i in seqs for i in range(count - 10, count)),
            "summary": summary}


def check_real(ev, marks=None, topo=None, ping=None, ping_count=None):
    """Şüpheli her durumda GEÇTİ verilmez."""
    marks = marks or {}
    probs, notes = [], []
    first = {}
    for name in ORDER:
        c = [e for e in ev if e.get("event") == name]
        if not c:
            probs.append("%s olayı YOK" % name)
        else:
            first[name] = c[0]["t_epoch"]
    downs = {_link(e) for e in ev if e.get("event") == "LINK_DOWN"}
    print("LINK_DOWN bağlantıları:", [sorted(d) for d in downs], "| olaylar:", {n: cnt(ev, n) for n in ORDER})
    if downs != {CUT}:
        probs.append("yalnızca OVS-1↔OVS-2 (8f46:17↔3841:4) düşmeliydi; düşenler: %s" % [sorted(d) for d in downs])
    if len(first) == len(ORDER):
        ts = [first[n] for n in ORDER]
        if ts != sorted(ts):
            probs.append("olay sırası yanlış: " + ", ".join("%s@%.1f" % (n, first[n] - ts[0]) for n in ORDER))
    for bad in ("SWITCH_REMOVED", "NO_ALTERNATIVE_PATH", "PORT_STATE_CHANGE"):
        if cnt(ev, bad):
            probs.append("beklenmeyen olay %s=%d (switch kaybı şüphesi: test geçersiz, tekrarlayın)" % (bad, cnt(ev, bad)))
    # Duraksama olayları: arıza zincirinin [Suspend, FAILBACK_COMPLETE+5 sn] penceresindeyse test geçersiz; pencere DIŞINDAysa yalnızca not
    # (koruma çalıştı; gerçek arıza algısını etkileyemez). Zincir eksikse hepsi şüpheli sayılır.
    win_lo = (marks.get("suspend_epoch") or 0) - 5
    win_hi = first.get("FAILBACK_COMPLETE", float("inf")) + 5
    for name in ("CONTROLLER_STALL", "LINK_DELETE_DEFERRED", "LINK_STALL_SUPPRESSED"):
        inside = [e for e in ev if e.get("event") == name and win_lo <= e["t_epoch"] <= win_hi]
        outside = [e for e in ev if e.get("event") == name and e not in inside]
        if inside:
            probs.append("%s=%d arıza zinciri penceresinde: duraksama algılamayı etkilemiş olabilir (tekrarlayın)" % (name, len(inside)))
        if outside:
            notes.append("%s=%d zincirin DIŞINDA (%s): bilgi" % (name, len(outside), ", ".join("%+.1fs" % (e["t_epoch"] - first.get("FAILBACK_COMPLETE", win_lo)) for e in outside[:1])
                                                                        + " FAILBACK_COMPLETE'e göre"))
    if cnt(ev, "LINK_STALL_SUPPRESSED") and any(e.get("event") == "LINK_STALL_SUPPRESSED" for e in ev) and cnt(ev, "LINK_DOWN") != 1:
        probs.append("bastırma var ama LINK_DOWN sayısı 1 değil")
    if cnt(ev, "LINK_DOWN") != 1 or cnt(ev, "LINK_UP") != 1:
        probs.append("LINK_DOWN=%d LINK_UP=%d (her biri tam 1 olmalı)" % (cnt(ev, "LINK_DOWN"), cnt(ev, "LINK_UP")))
    sus, res = marks.get("suspend_epoch"), marks.get("resume_epoch")
    if not (sus and res):
        probs.append("suspend-mark / resume-mark kaydı yok")
    else:
        if "LINK_DOWN" in first:
            d = first["LINK_DOWN"] - sus
            notes.append("Suspend→LINK_DOWN %.1f sn" % d)
            if not (0 <= d <= 20):
                probs.append("LINK_DOWN Suspend'den %.1f sn sonra (0–20 beklenir; Suspend öncesiyse sahte arıza)" % d)
        if "LINK_UP" in first:
            d = first["LINK_UP"] - res
            notes.append("Resume→LINK_UP %.1f sn" % d)
            if not (-3 <= d <= 20):
                probs.append("LINK_UP Resume'den %.1f sn sonra (−3…20 beklenir)" % d)
        if "FAILBACK_COMPLETE" in first:
            notes.append("Resume→FAILBACK_COMPLETE %.1f sn" % (first["FAILBACK_COMPLETE"] - res))
        hold = res - sus
        if not (20 <= hold <= 35):
            probs.append("Suspend süresi %.1f sn (≈25 sn beklenir)" % hold)
    if topo is None:
        probs.append("test sonrası topoloji doğrulanamadı")
    else:
        notes.append("sonraki topoloji %s" % topo)
        if not topo_ok(topo):
            probs.append("test sonrası topoloji 4 switch/4 UP bağlantı/2 host/taze state değil: %s" % topo)
    if ping is None:
        probs.append("ping dosyası verilmedi (--ping): kesintisizlik doğrulanamadı")
    else:
        notes.append("ping %s" % ping)
        if not ping["summary"]:
            probs.append("ping bitmemiş (özet satırı yok)")
        if ping["received"] == 0 or ping["max_consecutive_loss"] > 20 or not ping["tail_ok"]:
            probs.append("ping kesintisiz sürmedi/toparlanmadı: %s" % ping)
        if ping["missing"] == 0:
            probs.append("ping kaybı 0: Suspend trafiği etkilemediyse test geçersiz (doğru bağlantı mı?)")
    print("\n".join(" - " + n for n in notes))
    if probs:
        return "BAŞARISIZ/ŞÜPHELİ", " | ".join(probs)
    return "GEÇTİ", "LINK_DOWN→LINK_FAILURE→PATH_ACTIVE→LINK_UP→FAILBACK_COMPLETE doğru sırada, yalnız kesilen bağlantı, topoloji 4/4, ping toparlandı"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("mark", "stall", "check-stall", "check-real", "pre", "suspend-mark", "resume-mark"))
    ap.add_argument("--ping")
    ap.add_argument("--ping-count", type=int, default=130)
    ap.add_argument("--state-file", default=ST)
    ap.add_argument("--secs", type=float, default=12.0)
    ap.add_argument("--file")
    ap.add_argument("--offset", type=int)
    a = ap.parse_args()
    if a.cmd in ("mark", "pre"):
        pid, path = controller()
        if a.cmd == "pre":
            t = read_state()
            print("topoloji:", t)
            if not topo_ok(t):
                print("HAZIR DEĞİL: 4 switch, 4 UP bağlantı, 2 host (ping başlamış olmalı), taze state, failed_links=0 gerekir")
                return 1
        off = os.path.getsize(path)
        open(OFF, "w").write("%s\n%d\n" % (path, off))
        json.dump({"path": path, "offset": off, "marked_epoch": time.time()}, open(a.state_file, "w"))
        print("%skaydedildi: %s @ %d bayt (controller pid %d)" % ("HAZIR — " if a.cmd == "pre" else "", path, off, pid))
        return 0
    if a.cmd in ("suspend-mark", "resume-mark"):
        d = json.load(open(a.state_file))
        key = "suspend_epoch" if a.cmd == "suspend-mark" else "resume_epoch"
        if key in d:
            print("HATA: %s zaten kayıtlı; testi 'pre' ile yeniden başlatın" % key)
            return 1
        d[key] = time.time()
        json.dump(d, open(a.state_file, "w"))
        print("%s kaydedildi: %s UTC — ŞİMDİ GNS3'te %s uygulayın" % (key, time.strftime("%H:%M:%S", time.gmtime(d[key])), "SUSPEND" if key.startswith("s") else "RESUME"))
        return 0
    if a.cmd == "stall":
        pid, path = controller()
        print("Controller (pid %d) %.0f sn DURDURULACAK (yalnız bu süreç; GNS3'e dokunulmaz)…" % (pid, a.secs))
        os.kill(pid, signal.SIGSTOP)
        try:
            time.sleep(a.secs)
        finally:
            os.kill(pid, signal.SIGCONT)
        print("devam ettirildi; 15 sn bekleyin, sonra: check-stall")
        return 0
    marks = {}
    if a.file:
        path, off = a.file, a.offset or 0
        if os.path.exists(a.state_file):
            marks = json.load(open(a.state_file))
    else:
        marks = json.load(open(a.state_file))
        path, off = marks["path"], int(marks["offset"])
    ev = events_after(path, off)
    if a.cmd == "check-stall":
        v, why = check_stall(ev)
    else:
        v, why = check_real(ev, marks, read_state() if not a.file else marks.get("topo"), parse_ping(a.ping, a.ping_count) if a.ping else None)
    print("SONUÇ: %s — %s" % (v, why))
    return 0 if v == "GEÇTİ" else 1


if __name__ == "__main__":
    sys.exit(main())
