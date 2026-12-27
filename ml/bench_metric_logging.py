#!/usr/bin/env python3
"""MonitoringAgent günlükleme maliyeti ölçümü (ÇEVRİMDIŞI; controller/GNS3 gerekmez). Canlı donmaların nedenini KANITLAMAZ;
yalnızca günlük satırlarının bir poll'a (59 port) eklediği CPU süresini ve disk hacmini ölçer.
Çalıştırma: python3 ml/bench_metric_logging.py [--polls 2000] [--out /tmp/x.log]"""
import argparse, json, logging, os, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agents import MonitoringAgent
from utils.event_bus import EventBus, PORT_STATS_UPDATE, PORT_STATUS_UPDATE

PORTS = {}
for k, p in json.load(open(os.path.join(ROOT, "ml", "topology_v4.json")))["ports"]:
    PORTS.setdefault(int(k, 16), []).append(p)


def bench(mode, polls, path):
    lg = logging.getLogger("bench." + mode); lg.setLevel(logging.INFO); lg.propagate = False
    lg.handlers[:] = []
    f = open(path, "w", buffering=1)                      # nohup ... >> controller.log gibi satır arabellekli akış
    lg.addHandler(logging.StreamHandler(f))
    bus = EventBus(lg); MonitoringAgent(bus, lg, metric_log=mode)
    for d, ps in PORTS.items():
        bus.publish(PORT_STATUS_UPDATE, {"dpid": d, "ports": [{"port_no": p, "name": "eth%d" % p, "link_up": True, "admin_up": True} for p in ps]})
    pay = lambda d, ps, i: {"dpid": d, "timestamp": 5.0 * i, "ports": [
        {"port_no": p, "rx_bytes": 1000 * i * p, "tx_bytes": 500 * i * p, "rx_packets": 10 * i, "tx_packets": 5 * i,
         "rx_errors": 0, "tx_errors": 0, "rx_dropped": 0, "tx_dropped": 0, "duration_sec": 5 * i, "duration_nsec": 0} for p in ps]}
    for i in range(2):                                    # ısınma
        for d, ps in PORTS.items(): bus.publish(PORT_STATS_UPDATE, pay(d, ps, i))
    ts = []
    for i in range(2, polls + 2):
        t = time.perf_counter()
        for d, ps in PORTS.items(): bus.publish(PORT_STATS_UPDATE, pay(d, ps, i))
        ts.append(time.perf_counter() - t)
    f.close(); ts.sort()
    return {"mode": mode, "polls": polls, "median_us_per_poll": round(ts[len(ts) // 2] * 1e6), "p99_us": round(ts[int(len(ts) * .99)] * 1e6),
            "max_us": round(ts[-1] * 1e6), "bytes_per_poll": round(os.path.getsize(path) / (polls + 2)),
            "MB_per_hour": round(os.path.getsize(path) / (polls + 2) * 720 / 1e6, 2)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--polls", type=int, default=2000); ap.add_argument("--out", default="/tmp/bench_metric.log")
    a = ap.parse_args()
    for m in ("full", "sampled", "summary", "off"):
        print(json.dumps(bench(m, a.polls, a.out)))
    os.unlink(a.out)
