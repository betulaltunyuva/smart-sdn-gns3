"""
Smart SDN (GNS3) - Aşama 9 v3: kontrollü, geri alınabilir CONGESTION sürücüsü

Bir OVS konteynerinin ISL arayüzüne (host netns'inde `nsenter` ile) tc kuralı
uygular: LLDP (0x88cc) öncelikli band 1'e, diğer her şey TBF ile sınırlı band 3'e.
Sonra kaynak host'tan doyurucu TCP akışı gönderir, aynı anda uçtan uca ping ölçer.

Zaman çizelgesi: [pre: kısıt yok, yük yok] [kısıt + yük: duration] [post: kısıt kaldırıldı]

Güvenlik
  * tc yalnızca verilen OVS/iface üzerinde, `sudo -n nsenter` ile; sudo bileti
    gerekir (`sudo -v`). Kural uygulanmadan önce bağımsız bir "watchdog" (sudo sh
    sleep N; tc qdisc del) başlatılır: betik ölse bile kural kendiliğinden kalkar.
  * finally bloğunda kural silinir ve `tc qdisc show` ile doğrulanır.
  * Abort: edge_count düşmesi, yük ortalaması, ping döngüsü takılması.
  * CONGESTION anotasyonu YALNIZ kanıt varsa yazılır: tbf `dropped>0` VE
    (yük sırasında RTT ortalaması taban çizgisinin >=2 katı VEYA ping kaybı>0)
    VE ölçülen kaynak TX hızı sınırın <= %115'i.
  * Çıktı dosyaları varsa başlamaz (üzerine yazılmaz).

Kullanım:  python3 -m utils.congestion_experiment run --confirm --experiment-id X
             --ovs 1 --iface eth1 --rate-kbit 1000 --src A1 --duration 60
           python3 -m utils.congestion_experiment cleanup --ovs 1 --iface eth1
"""

import argparse
import csv
import datetime
import json
import os
import re
import subprocess
import sys
import time

from utils import dataset_labels as dl
from utils import e2e_ping_collector as pc
from utils import load_experiment as le

SUFFIX = "f281cd99-94ce-4bb7-aa2f-347e96ba6b32"
IPS = {"A1": "10.0.0.101", "A2": "10.0.0.102"}
PORT = 5002
OUT_DIR = os.path.join("datasets", "stage9_v3_experiments")
STATE = os.path.join("runtime", "state.json")


def utc():
    return datetime.datetime.now(datetime.timezone.utc)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (t.microsecond // 1000)


def run(argv, timeout=20):
    r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr


def container(n):
    return {"A1": "GNS3.AlpineLinux-1.", "A2": "GNS3.AlpineLinux-2."}.get(
        n, "GNS3.OpenvSwitch-%s." % n) + SUFFIX


def ovs_pid(n):
    rc, out, _ = run(["docker", "inspect", "-f", "{{.State.Pid}}",
                      container(str(n))])
    return int(out.strip())


def tc(pid, args, timeout=15):
    return run(["sudo", "-n", "nsenter", "-t", str(pid), "-n", "tc"] + args,
               timeout)


def tbf_stats(text):
    m = re.search(r"qdisc tbf .*?Sent (\d+) bytes (\d+) pkt \(dropped (\d+), "
                  r"overlimits (\d+)", text, re.S)
    return None if not m else {"bytes": int(m.group(1)),
                               "pkts": int(m.group(2)),
                               "dropped": int(m.group(3)),
                               "overlimits": int(m.group(4))}


def tc_clean(pid, iface):
    rc, out, err = tc(pid, ["qdisc", "show", "dev", iface])
    return rc == 0 and "prio" not in out and "tbf" not in out, out + err


def read_state():
    with open(STATE, encoding="utf-8") as f:
        return json.load(f)


def controller_ok():
    try:
        d = read_state()
        return (d["controller"]["status"] == "ONLINE"
                and d["topology"]["edge_count"] == 4
                and len(d["recovery"]["hosts"]) >= 2
                and time.time() - d["timestamp"] < 10), d
    except Exception as e:  # noqa
        return False, {"err": str(e)}


def load_avg():
    with open("/proc/loadavg") as f:
        return float(f.read().split()[0])


def cmd_cleanup(a):
    pid = ovs_pid(a.ovs)
    rc, out, err = tc(pid, ["qdisc", "del", "dev", a.iface, "root"])
    ok, txt = tc_clean(pid, a.iface)
    print("cleanup rc=%s temiz=%s\n%s" % (rc, ok, txt))
    return 0 if ok else 1


def cmd_run(a):
    if not a.confirm:
        print("run için --confirm gerekir")
        return 2
    eid = pc.validate_name(a.experiment_id, "experiment_id")
    d = a.out_dir
    f = {k: os.path.join(d, "%s_%s" % (eid, k)) for k in
         ("ping.csv", "tc_apply.txt", "tc_after.txt", "tc_cleanup.txt",
          "sayac.csv", "ozet.json")}
    f["ann"] = os.path.join(d, "annotations_%s.csv" % eid)
    for p in f.values():
        if os.path.exists(p):
            print("Çıktı var, başlamıyorum:", p)
            return 2
    src, dst = a.src, ("A2" if a.src == "A1" else "A1")
    pid = ovs_pid(a.ovs)
    ping_src = "A1"  # ping her zaman A1 -> A2 (her iki yön de aynı kısıttan etkilenmez); aşağıya bakın
    summary = {"experiment_id": eid, "ovs": a.ovs, "iface": a.iface,
               "rate_kbit": a.rate_kbit, "burst_kb": a.burst_kb,
               "load_src": src, "load_dst": dst, "status": "ABORT",
               "abort_reason": None}

    # ---- ön kontrol
    problems = []
    ok, st = controller_ok()
    if not ok:
        problems.append("controller/topoloji kararlı değil")
    else:
        env = le.LoadExperiment._read_environ(st["controller"]["pid"])
        if env.get("SDN_DATASET_EXPERIMENT") != eid or \
                env.get("SDN_DATASET_LABEL") != "CONGESTION":
            problems.append("controller ortamı uyuşmuyor: %r/%r" % (
                env.get("SDN_DATASET_EXPERIMENT"), env.get("SDN_DATASET_LABEL")))
    if load_avg() > a.max_loadavg:
        problems.append("yük ortalaması yüksek")
    clean, txt = tc_clean(pid, a.iface)
    if not clean:
        problems.append("iface üzerinde zaten tc kuralı var / sudo yok: " + txt[:120])
    for n in ("A1", "A2"):
        rc, out, _ = run(["docker", "exec", container(n), "sh", "-c",
                          le.LIVE_NC_SCRIPT])
        if out.strip():
            problems.append("%s üzerinde canlı nc var" % n)
    if problems:
        print("ÖN KONTROL BAŞARISIZ:\n  " + "\n  ".join(problems))
        return 1
    print("ön kontrol OK")

    total = a.pre + a.duration + a.post
    ping = subprocess.Popen(
        [sys.executable, "-m", "utils.e2e_ping_collector", "run",
         "--src-container", container("A1"), "--dst-ip", IPS["A2"],
         "--experiment-id", eid, "--interval", "1", "--duration", str(total),
         "-o", f["ping.csv"]], stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    t_ping0 = utc()
    watchdog = None
    sender = None
    applied = False
    load_t0 = load_t1 = None
    try:
        time.sleep(a.pre)
        # --- watchdog + tc uygula
        watchdog = subprocess.Popen(
            ["sudo", "-n", "sh", "-c",
             'sleep "$1"; nsenter -t "$2" -n tc qdisc del dev "$3" root '
             '>/dev/null 2>&1', "sh", str(a.watchdog_sec), str(pid), a.iface],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        steps = [
            ["qdisc", "add", "dev", a.iface, "root", "handle", "1:", "prio",
             "bands", "3", "priomap"] + ["2"] * 16,
            ["filter", "add", "dev", a.iface, "parent", "1:", "protocol",
             "0x88cc", "prio", "1", "u32", "match", "u32", "0", "0",
             "flowid", "1:1"],
            ["qdisc", "add", "dev", a.iface, "parent", "1:3", "handle", "30:",
             "tbf", "rate", "%dkbit" % a.rate_kbit, "burst",
             "%dkb" % a.burst_kb, "latency", "50ms"]]
        applied = True
        for s in steps:
            rc, out, err = tc(pid, s)
            if rc != 0:
                raise RuntimeError("tc hata: %s %s" % (s, err))
        rc, out, _ = tc(pid, ["-s", "qdisc", "show", "dev", a.iface])
        with open(f["tc_apply.txt"], "w") as fh:
            fh.write(out)
        # --- yük
        run(["docker", "exec", "-d", container(dst), "sh", "-c",
             "timeout %d nc -l -p %d > /dev/null" % (a.duration + 20, PORT)])
        time.sleep(1)
        c0 = le.parse_net_dev(run(["docker", "exec", container(src), "cat",
                                   "/proc/net/dev"])[1])
        load_t0 = utc()
        sender = subprocess.Popen(
            ["docker", "exec", container(src), "sh", "-c",
             "timeout %d sh -c 'dd if=/dev/zero bs=1400 2>/dev/null | "
             "nc -w 5 %s %d'" % (a.duration, IPS[dst], PORT)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        samples = [(time.monotonic(), c0)]
        end = time.monotonic() + a.duration
        while time.monotonic() < end:
            time.sleep(2)
            if not controller_ok()[0]:
                raise RuntimeError("controller/topoloji bozuldu (edge/state)")
            if load_avg() > a.max_loadavg:
                raise RuntimeError("yük ortalaması aşıldı")
            c = le.parse_net_dev(run(["docker", "exec", container(src), "cat",
                                      "/proc/net/dev"])[1])
            if c:
                samples.append((time.monotonic(), c))
        load_t1 = utc()
        rc, out, _ = tc(pid, ["-s", "qdisc", "show", "dev", a.iface])
        with open(f["tc_after.txt"], "w") as fh:
            fh.write(out)
        summary["tc_tbf_load"] = tbf_stats(out)
        with open(f["sayac.csv"], "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["t_mono", "tx_bytes", "rx_bytes"])
            for t, c in samples:
                w.writerow(["%.2f" % t, c["tx_bytes"], c["rx_bytes"]])
        if len(samples) >= 2:
            (ta, ca), (tb, cb) = samples[0], samples[-1]
            summary["measured_src_tx_mbps"] = round(
                (cb["tx_bytes"] - ca["tx_bytes"]) * 8 / (tb - ta) / 1e6, 4)
        summary["status"] = "LOAD_DONE"
    except Exception as e:  # noqa
        summary["abort_reason"] = "%s: %s" % (type(e).__name__, e)
        print("ABORT:", summary["abort_reason"])
    finally:
        # yük + kural temizliği
        for n in ("A1", "A2"):
            run(["docker", "exec", container(n), "sh", "-c",
                 "pkill -x nc; pkill -x dd; true"])
        if sender and sender.poll() is None:
            sender.terminate()
        if applied:
            tc(pid, ["qdisc", "del", "dev", a.iface, "root"])
        clean, txt = tc_clean(pid, a.iface)
        with open(f["tc_cleanup.txt"], "w") as fh:
            fh.write(txt)
        summary["tc_removed_verified"] = clean
        if watchdog and watchdog.poll() is None:
            watchdog.terminate()
        left = [n for n in ("A1", "A2") if run(
            ["docker", "exec", container(n), "sh", "-c",
             le.LIVE_NC_SCRIPT])[1].strip()]
        summary["cleanup_no_nc_left"] = not left
        print("tc kuralı kaldırıldı ve doğrulandı:", clean)

    # ping bitmesini bekle (post süresi)
    try:
        ping.wait(timeout=total + 30)
    except subprocess.TimeoutExpired:
        ping.terminate()
    summary["ping_start_utc"] = iso(t_ping0)
    summary["load_start_utc"] = iso(load_t0) if load_t0 else None
    summary["load_end_utc"] = iso(load_t1) if load_t1 else None
    ok, st = controller_ok()
    summary["controller_ok_after"] = ok

    if summary["status"] == "LOAD_DONE" and load_t0 and load_t1 and \
            os.path.exists(f["ping.csv"]):
        base = le.phase_stats(f["ping.csv"], t_ping0, load_t0)
        load = le.phase_stats(f["ping.csv"], load_t0, load_t1)
        post = le.phase_stats(f["ping.csv"], load_t1,
                              utc() + datetime.timedelta(seconds=1))
        summary["ping_pre"], summary["ping_load"], summary["ping_post"] = \
            base, load, post
        tb = summary.get("tc_tbf_load") or {}
        meas = summary.get("measured_src_tx_mbps") or 0.0
        rtt_up = (base["rtt_mean_ms"] and load["rtt_mean_ms"] and
                  load["rtt_mean_ms"] >= 2 * base["rtt_mean_ms"])
        loss = (load["loss"] or 0) > 0
        ev = {"tbf_dropped_gt0": tb.get("dropped", 0) > 0,
              "rtt_ge_2x_or_loss": bool(rtt_up or loss),
              "rate_le_115pct_limit": meas <= a.rate_kbit / 1000.0 * 1.15,
              "tc_removed": summary["tc_removed_verified"],
              "controller_ok_after": ok,
              "no_nc_left": summary["cleanup_no_nc_left"]}
        summary["evidence"] = ev
        summary["congestion_verified"] = all(ev.values())
        if summary["congestion_verified"]:
            summary["status"] = "TAMAMLANDI"
            with open(f["ann"], "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["experiment_id", "start_utc", "end_utc", "label",
                            "evidence_type", "evidence_note"])
                w.writerow([eid, summary["load_start_utc"],
                            summary["load_end_utc"], "CONGESTION",
                            "tc_tbf_and_ping",
                            "OVS-%s %s tbf %d kbit; kaynak %s TX %.3f Mbps; "
                            "tbf dropped=%d; ping kayip %% %.1f, RTT ort %.1f->%.1f ms"
                            % (a.ovs, a.iface, a.rate_kbit, src, meas,
                               tb.get("dropped", 0),
                               load["loss_percent"] or 0,
                               base["rtt_mean_ms"] or 0,
                               load["rtt_mean_ms"] or 0)])
        else:
            summary["status"] = "KANIT_YETERSIZ"
    with open(f["ozet.json"], "w") as fh:
        json.dump(summary, fh, indent=1)
    print(json.dumps(summary, indent=1))
    return 0 if summary["status"] == "TAMAMLANDI" else 1


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "cleanup"))
    p.add_argument("--experiment-id")
    p.add_argument("--ovs", type=int, default=1)
    p.add_argument("--iface", default="eth1")
    p.add_argument("--rate-kbit", type=int, default=1000)
    p.add_argument("--burst-kb", type=int, default=15)
    p.add_argument("--src", choices=("A1", "A2"), default="A1")
    p.add_argument("--duration", type=int, default=60)
    p.add_argument("--pre", type=int, default=15)
    p.add_argument("--post", type=int, default=20)
    p.add_argument("--watchdog-sec", type=int, default=240)
    p.add_argument("--max-loadavg", type=float, default=6.0)
    p.add_argument("--out-dir", default=OUT_DIR)
    p.add_argument("--confirm", action="store_true")
    a = p.parse_args(argv)
    if a.mode == "cleanup":
        return cmd_cleanup(a)
    if not (200 <= a.rate_kbit <= 8000 and 10 <= a.duration <= 120):
        print("rate 200-8000 kbit, süre 10-120 sn olmalı")
        return 2
    return cmd_run(a)


if __name__ == "__main__":
    sys.exit(main())
