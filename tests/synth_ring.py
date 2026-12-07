"""Test yardımcısı: gerçek 4-anahtarlı halka topolojisinin (ml/topology_v4.json) sentetik PORT_METRICS akışı.
Yalnızca standart kütüphane. Saat/ağ/GNS3 gerekmez. Sayaçlar bağlantı uçlarında TUTARLIDIR (a.tx == b.rx),
ölü bağlantıda ise bir uç göndermeye devam eder, karşı uç almaz (gerçek Suspend imzası)."""
import json
import os

TOPO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ml", "topology_v4.json")
DT = 5.0


def load():
    t = json.load(open(TOPO, encoding="utf-8"))
    ports = [tuple(p) for p in t["ports"]]
    links = [(tuple(a), tuple(b)) for a, b in t["links"]]
    return ports, links, [tuple(h) for h in t["hosts_documentation_only"]]


class SynthRing(object):
    def __init__(self, dead_from_cycle=None, dead_link=0, traffic_pkts=5, pkt_bytes=100, lldp_pkts=1):
        self.ports, self.links, self.hosts = load()
        self.dead_from, self.dead_link = dead_from_cycle, dead_link
        self.traffic, self.pb, self.lldp = traffic_pkts, pkt_bytes, lldp_pkts
        self.c = {p: {"rx": 0, "tx": 0} for p in self.ports}
        self.cycle = 0

    def step(self):
        """Bir istatistik döngüsü; her port için PORT_METRICS benzeri sözlük listesi döner."""
        dead = self.dead_from is not None and self.cycle >= self.dead_from
        d = {p: {"rx": 0, "tx": 0} for p in self.ports}
        active = [i for i in range(len(self.links)) if not (dead and i == self.dead_link)]
        path_links = [0] if not dead else [i for i in range(len(self.links)) if i != self.dead_link]
        for i, (a, b) in enumerate(self.links):
            up = not (dead and i == self.dead_link)
            n = self.lldp + (self.traffic if i in path_links else 0)
            d[a]["tx"] += n; d[b]["tx"] += n
            if up:
                d[b]["rx"] += n; d[a]["rx"] += n
        for h in self.hosts:
            d[h]["tx"] += self.traffic; d[h]["rx"] += self.traffic
        out = []
        for p in self.ports:
            self.c[p]["rx"] += d[p]["rx"]; self.c[p]["tx"] += d[p]["tx"]
            k, port = p
            rxb, txb = d[p]["rx"] * self.pb, d[p]["tx"] * self.pb
            out.append({"dpid": int(k, 16), "port_no": port, "name": "eth%d" % port, "link_up": True, "admin_up": True,
                        "interval_sec": DT, "rx_bytes_per_sec": rxb / DT, "tx_bytes_per_sec": txb / DT,
                        "rx_mbps": rxb * 8 / 1e6 / DT, "tx_mbps": txb * 8 / 1e6 / DT,
                        "throughput_mbps": (rxb + txb) * 8 / 1e6 / DT, "rx_pps": d[p]["rx"] / DT, "tx_pps": d[p]["tx"] / DT,
                        "packet_rate": (d[p]["rx"] + d[p]["tx"]) / DT, "rx_packets": self.c[p]["rx"],
                        "tx_packets": self.c[p]["tx"], "rx_bytes": self.c[p]["rx"] * self.pb, "tx_bytes": self.c[p]["tx"] * self.pb,
                        "rx_errors": 0, "tx_errors": 0, "rx_dropped": 0, "tx_dropped": 0})
        self.cycle += 1
        return out
