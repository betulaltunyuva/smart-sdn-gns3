"""
Smart SDN (GNS3) - Aşama 9 v3: yarı otomatik FAILURE deney kaydedici

Bağlantıyı GNS3'te OPERATÖR kapatır (Suspend) ve açar (Resume); bu betik hiçbir
GNS3/OVS/Controller ayarını DEĞİŞTİRMEZ, yalnızca ölçer ve kaydeder:
  * uçtan uca ping (utils.e2e_ping_collector), 1 sn aralık
  * runtime/state.json: failed_links, edge_count, recovery sayaçları
    (paths_activated, active_sessions, failbacks_completed) önce/sonra
  * OVS'lerde recovery akışları (cookie 0x6E) - arıza öncesi/sırası/sonrası,
    n_packets farkıyla alternatif yolun gerçekten trafik taşıdığı
  * Controller log kesiti (deney süresince eklenen satırlar)
Operatöre masaüstü bildirimi (notify-send) + terminal çıktısı ile
"ŞİMDİ SUSPEND / RESUME" bildirir. Kapanma/açılma anları Controller'ın
state.json'unda gözlenen UTC zamanlardır.

Başarı ölçütleri (hepsi gerekir)
  * BEKLENEN bağlantı (yalnızca o) FAILED göründü ve sonra eski haline döndü
  * edge_count tekrar 4, failed_links boş, Controller ONLINE
  * arıza yolu etkiliyorsa (--on-path): paths_activated ARTTI, failbacks_completed
    ARTTI, alternatif yoldaki ara anahtarlarda cookie 0x6E akışlarının
    n_packets değeri arıza sırasında ARTTI ve ping arızadan sonra yanıt verdi
  * yolu etkilemeyen bağlantıda (--off-path): recovery oturumu BEKLENMEZ,
    ping kesintisi ölçülüp raporlanır
FAILURE anotasyonu yalnız başarı durumunda yazılır.
"""

import argparse
import csv
import datetime
import json
import os
import signal
import subprocess
import sys
import time

from utils import e2e_ping_collector as pc
from utils import load_experiment as le

SUFFIX = "f281cd99-94ce-4bb7-aa2f-347e96ba6b32"
DP = {"1": "0000a6e4b3448f46", "2": "0000ee18eefc3841",
      "3": "00002ee93494ae4b", "4": "0000c2e223c3c544"}
# bağlantı -> (OVS a, OVS b, açıklama, alternatif yolda ara OVS'ler)
LINKS = {
    "L1": ("1", "3", "OVS-1 eth5 <-> OVS-3 eth5"),
    "L2": ("1", "2", "OVS-1 eth1 <-> OVS-2 eth0"),
    "L3": ("2", "4", "OVS-2 eth5 <-> OVS-4 eth6"),
    "L4": ("3", "4", "OVS-3 eth6 <-> OVS-4 eth5"),
}
OUT_DIR = os.path.join("datasets", "stage9_v3_experiments")
STATE = os.path.join("runtime", "state.json")
LOG = os.path.join("logs", "controller.log")


def utc():
    return datetime.datetime.now(datetime.timezone.utc)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (t.microsecond // 1000)


def cname(n):
    return {"A1": "GNS3.AlpineLinux-1.", "A2": "GNS3.AlpineLinux-2."}.get(
        n, "GNS3.OpenvSwitch-%s." % n) + SUFFIX


def state():
    with open(STATE, encoding="utf-8") as f:
        return json.load(f)


def counters(d):
    r = d["agents"]["recovery"]
    return {k: r.get(k) for k in ("paths_activated", "active_sessions",
                                  "failbacks_completed", "failback_pending")}


def failed_set(d):
    return {frozenset((l["a"], l["b"])) for l in d.get("failed_links", [])
            if l.get("status") == "FAILED"}


def flows(ovs):
    r = subprocess.run(["docker", "exec", cname(ovs), "ovs-ofctl", "-O",
                        "OpenFlow13", "dump-flows", "br0", "cookie=0x6e/-1"],
                       capture_output=True, text=True, timeout=15)
    return r.stdout


def flow_pkts(text):
    tot = 0
    for line in text.splitlines():
        if "n_packets=" in line:
            tot += int(line.split("n_packets=")[1].split(",")[0])
    return tot


def notify(msg):
    print("\a>>> " + msg, flush=True)
    try:
        subprocess.run(["notify-send", "-u", "critical", "SDN FAILURE deneyi",
                        msg], timeout=5)
    except Exception:  # noqa
        pass


def stable_ok():
    d = state()
    return (d["controller"]["status"] == "ONLINE"
            and d["topology"]["edge_count"] == 4
            and not failed_set(d) and len(d["recovery"]["hosts"]) >= 2
            and time.time() - d["timestamp"] < 10), d


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--experiment-id", required=True)
    p.add_argument("--link", choices=sorted(LINKS), required=True)
    p.add_argument("--on-path", action="store_true",
                   help="bağlantı A1<->A2 yolu üzerinde (recovery beklenir)")
    p.add_argument("--pre", type=int, default=20)
    p.add_argument("--down", type=int, default=30,
                   help="bağlantının kapalı kalacağı süre (sn)")
    p.add_argument("--post", type=int, default=60,
                   help="Resume sonrası izleme (failback için)")
    p.add_argument("--wait-op", type=int, default=45,
                   help="operatörün Suspend/Resume için en fazla bekleme sn")
    p.add_argument("--out-dir", default=OUT_DIR)
    p.add_argument("--confirm", action="store_true")
    a = p.parse_args(argv)
    if not a.confirm:
        print("--confirm gerekir")
        return 2
    eid = pc.validate_name(a.experiment_id, "experiment_id")
    oa, ob, desc = LINKS[a.link]
    want = frozenset((DP[oa], DP[ob]))
    f = {k: os.path.join(a.out_dir, "%s_%s" % (eid, k)) for k in
         ("ping.csv", "ozet.json", "controller_log.txt", "flows.json")}
    f["ann"] = os.path.join(a.out_dir, "annotations_%s.csv" % eid)
    for pth in f.values():
        if os.path.exists(pth):
            print("Çıktı var, başlamıyorum:", pth)
            return 2
    ok, d0 = stable_ok()
    if not ok:
        print("ÖN KONTROL BAŞARISIZ: Controller/topoloji kararlı değil")
        return 1
    env = le.LoadExperiment._read_environ(d0["controller"]["pid"])
    if env.get("SDN_DATASET_EXPERIMENT") != eid or \
            env.get("SDN_DATASET_LABEL") != "FAILURE":
        print("ÖN KONTROL BAŞARISIZ: controller ortamı uyuşmuyor",
              env.get("SDN_DATASET_EXPERIMENT"), env.get("SDN_DATASET_LABEL"))
        return 1
    if le.LoadExperiment._read_loadavg() > 6.0:
        print("yük ortalaması yüksek")
        return 1

    S = {"experiment_id": eid, "link": a.link, "link_desc": desc,
         "on_path": a.on_path, "status": "ABORT", "abort_reason": None,
         "counters_before": counters(d0)}
    log_off = os.path.getsize(LOG)
    fl = {"before": {o: flows(o) for o in "1234"}}
    total = a.pre + a.wait_op + a.down + a.wait_op + a.post
    ping = subprocess.Popen(
        [sys.executable, "-m", "utils.e2e_ping_collector", "run",
         "--src-container", cname("A1"), "--dst-ip", "10.0.0.102",
         "--experiment-id", eid, "--interval", "1", "--duration",
         str(total), "-o", f["ping.csv"]],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    S["ping_start_utc"] = iso(utc())
    t_down = t_up = None
    try:
        time.sleep(a.pre)
        notify("ŞİMDİ SUSPEND: %s (%s)" % (a.link, desc))
        S["suspend_prompt_utc"] = iso(utc())
        end = time.time() + a.wait_op
        while time.time() < end and t_down is None:
            time.sleep(0.5)
            fs = failed_set(state())
            if fs:
                if fs != {want}:
                    raise RuntimeError("YANLIŞ bağlantı kapandı (%s); hemen "
                                       "Resume edin" % fs)
                t_down = utc()
        if t_down is None:
            raise RuntimeError("Suspend algılanmadı (zaman aşımı)")
        S["link_down_detected_utc"] = iso(t_down)
        S["counters_at_down"] = counters(state())
        time.sleep(min(15, a.down // 2))
        fl["during"] = {o: flows(o) for o in "1234"}
        S["counters_during"] = counters(state())
        left = a.down - min(15, a.down // 2)
        time.sleep(max(left - 2, 0))
        fl["during_late"] = {o: flows(o) for o in "1234"}
        notify("ŞİMDİ RESUME: %s (%s)" % (a.link, desc))
        S["resume_prompt_utc"] = iso(utc())
        end = time.time() + a.wait_op
        while time.time() < end and t_up is None:
            time.sleep(0.5)
            d = state()
            if not failed_set(d) and d["topology"]["edge_count"] == 4:
                t_up = utc()
        if t_up is None:
            raise RuntimeError("Resume algılanmadı (bağlantı hâlâ kapalı)")
        S["link_up_detected_utc"] = iso(t_up)
        end = time.time() + a.post
        while time.time() < end:
            time.sleep(2)
            c = counters(state())
            if not a.on_path or (c["failbacks_completed"] or 0) > (
                    S["counters_before"]["failbacks_completed"] or 0):
                if time.time() > end - a.post + 25:
                    break
        time.sleep(5)
        fl["after"] = {o: flows(o) for o in "1234"}
        S["status"] = "MEASURED"
    except Exception as e:  # noqa
        S["abort_reason"] = "%s: %s" % (type(e).__name__, e)
        notify("ABORT: " + S["abort_reason"])
    finally:
        ping.send_signal(signal.SIGINT)
        try:
            ping.wait(timeout=20)
        except subprocess.TimeoutExpired:
            ping.kill()
        S["ping_end_utc"] = iso(utc())
        with open(LOG, "rb") as lf:
            lf.seek(log_off)
            raw = lf.read().decode("utf-8", "replace")
        keep = [l for l in raw.splitlines() if any(k in l for k in (
            "LINK_", "[FAILURE]", "[ROUTING]", "[RECOVERY]", "TOPOLOGY_GRAPH"))]
        with open(f["controller_log.txt"], "w") as fh:
            fh.write("\n".join(keep) + "\n")
        with open(f["flows.json"], "w") as fh:
            json.dump(fl, fh, indent=1)
        ok2, d2 = stable_ok()
        S["counters_after"] = counters(d2) if "agents" in d2 else None
        S["restored"] = bool(ok2)

    if S["status"] == "MEASURED":
        cb, ca = S["counters_before"], S["counters_after"] or {}
        S["delta"] = {k: (ca.get(k) or 0) - (cb.get(k) or 0)
                      for k in ("paths_activated", "failbacks_completed")}
        S["delta"]["active_sessions_after"] = ca.get("active_sessions")
        # ping: kesinti süresi / kayıp
        rows = list(csv.DictReader(open(f["ping.csv"], newline="")))
        lost = [r for r in rows if r["status"] == "loss"]
        reply_after = [r for r in rows if r["status"] == "reply" and
                       r["t_sent_utc"] > S["link_up_detected_utc"]]
        S["ping"] = {"probes": len(rows), "loss": len(lost),
                     "replies_after_resume": len(reply_after),
                     "loss_times": [r["t_sent_utc"] for r in lost][:60]}
        mid = [o for o in "34"] if a.link in ("L2",) else []
        pk = {}
        for o in mid:
            pk[o] = flow_pkts(fl["during_late"][o]) - flow_pkts(
                fl["before"][o])
        S["alt_path_flow_packet_delta"] = pk
        ev = {"expected_link_failed_and_restored": True,
              "controller_ok_and_4_edges_after": S["restored"],
              "ping_replies_after_resume": len(reply_after) > 0}
        if a.on_path:
            ev["paths_activated_increased"] = S["delta"]["paths_activated"] > 0
            ev["failbacks_completed_increased"] = S["delta"][
                "failbacks_completed"] > 0
            ev["alt_path_flows_carried_packets"] = all(
                v > 0 for v in pk.values()) and bool(pk)
        S["evidence"] = ev
        S["verified"] = all(ev.values())
        S["status"] = "TAMAMLANDI" if S["verified"] else "KANIT_YETERSIZ"
        if S["verified"]:
            with open(f["ann"], "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["experiment_id", "start_utc", "end_utc", "label",
                            "evidence_type", "evidence_note"])
                w.writerow([eid, S["link_down_detected_utc"],
                            S["link_up_detected_utc"], "FAILURE",
                            "controller_link_down_on_path" if a.on_path
                            else "controller_link_down_off_path",
                            "%s %s kapali; ping kayip=%d; paths_activated +%d,"
                            " failbacks_completed +%d" % (
                                a.link, desc, S["ping"]["loss"],
                                S["delta"]["paths_activated"],
                                S["delta"]["failbacks_completed"])])
    with open(f["ozet.json"], "w") as fh:
        json.dump(S, fh, indent=1)
    print(json.dumps({k: v for k, v in S.items() if k != "ping"}, indent=1))
    print("ping:", json.dumps(S.get("ping", {}))[:400])
    return 0 if S["status"] == "TAMAMLANDI" else 1


if __name__ == "__main__":
    sys.exit(main())
