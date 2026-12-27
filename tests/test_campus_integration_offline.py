"""Kampüs - SDN entegrasyonu: çevrimdışı uçtan uca test (GNS3/switch/ağ yok).
    python3 -m pytest -q tests/test_campus_integration_offline.py

GERÇEK SDNController ve ajan kodu; benzetilmiş 4 OVS, VLAN'lı Ethernet anahtarları (STP yok), router-on-a-stick ve
uç cihazlarla çalışır. Kablolama GNS3 ile aynıdır: DIST-SW1 e7 - OVS-1 eth7 (port 8), DIST-SW2 e7 - OVS-2 eth7 (port 8).
Benzetim gerçek ağ kanıtı değildir; zamanlama, MTU ve başarım ölçmez.
"""
import collections
import logging
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import controller.sdn_controller as M
    from os_ken.lib.packet import arp, ethernet, icmp, ipv4, packet, vlan
    from os_ken.ofproto import ofproto_v1_3 as O, ofproto_v1_3_parser as P
except ImportError as exc:
    raise unittest.SkipTest("os_ken yok: %s" % exc)

S1, S2, S3, S4 = 0xa6e4b3448f46, 0xee18eefc3841, 0x2ee93494ae4b, 0xc2e223c3c544
ISL = [((S1, 17), (S2, 4)), ((S1, 4), (S3, 6)), ((S3, 7), (S4, 6)), ((S2, 6), (S4, 7))]
MAIN = ISL[0]
BCAST = "ff:ff:ff:ff:ff:ff"
NS = types.SimpleNamespace


def parse(data):
    pk = packet.Packet(data)
    tag = pk.get_protocols(vlan.vlan)
    return pk, pk.get_protocols(ethernet.ethernet)[0], (tag[0] if tag else None)


def frame(dst, src, vid, ethertype, protos):
    n = packet.Packet()
    n.add_protocol(ethernet.ethernet(dst, src, 0x8100 if vid else ethertype))
    if vid:
        n.add_protocol(vlan.vlan(vid=vid, ethertype=ethertype))
    for p in protos:
        n.add_protocol(p)
    n.serialize()
    return bytes(n.data)


class Ovs(object):
    """OpenFlow 1.3 anahtarı: Controller'ın gönderdiği gerçek FlowMod/PacketOut mesajlarını uygular."""
    ofproto, ofproto_parser = O, P

    def __init__(self, net, dpid, ports):
        self.net, self.id, self.flows = net, dpid, []
        self.ports = {p: None for p in ports}

    def send_msg(self, m):
        if isinstance(m, P.OFPPacketOut):
            self._output(m.actions, m.data)
        elif isinstance(m, P.OFPFlowMod):
            match = dict(m.match.items())
            if m.command == O.OFPFC_ADD:
                self.flows = [f for f in self.flows if (f[0], f[1]) != (m.priority, match)]
                self.flows.append((m.priority, match, m.instructions[0].actions, m.cookie))
            else:
                strict = m.command == O.OFPFC_DELETE_STRICT
                self.flows = [f for f in self.flows if not (f[3] == m.cookie and (
                    (f[0], f[1]) == (m.priority, match) if strict else all(f[1].get(k) == v for k, v in match.items())))]
        return True

    def _output(self, actions, data):
        for a in actions:
            self.net.send(self.id, a.port, data)

    def rx(self, port, data):
        _, e, _ = parse(data)
        key = {"in_port": port, "eth_src": e.src, "eth_dst": e.dst}
        hits = [f for f in self.flows if all(key.get(k) == v for k, v in f[1].items())]
        if not hits:
            return
        best = max(hits, key=lambda f: f[0])
        if best[0] == 0:
            self.net.packet_in += 1
            self.net.ctl.packet_in_handler(NS(msg=NS(datapath=self, match={"in_port": port}, data=data,
                                                     buffer_id=O.OFP_NO_BUFFER)))
        else:
            self.net.cookies[best[3]] += 1
            self._output(best[2], data)


class EthSwitch(object):
    """GNS3 Ethernet switch: VLAN'lı öğrenen anahtar; {port: vlan | None}, None = dot1q trunk (native 1). STP yok."""
    def __init__(self, net, name, ports):
        self.net, self.name, self.ports, self.table = net, name, ports, {}

    def rx(self, port, data):
        pk, e, tag = parse(data)
        access = self.ports[port]
        if tag and access is not None:
            return
        vid = tag.vid if tag else (access or 1)
        self.table[(vid, e.src)] = port
        known = None if e.dst == BCAST else self.table.get((vid, e.dst))
        protos = [p for p in pk.protocols if not isinstance(p, (ethernet.ethernet, vlan.vlan))]
        etype = tag.ethertype if tag else e.ethertype
        for p in ([known] if known is not None else self.ports):
            if p == port or (self.ports[p] is not None and self.ports[p] != vid):
                continue
            out_tag = vid if self.ports[p] is None and vid != 1 else None
            self.net.send(self.name, p, frame(e.dst, e.src, out_tag, etype, protos))


class Host(object):
    """ARP + ICMP echo. ifs: {vlan | None: ip}; router=True ise arayüzler arası yönlendirir."""
    def __init__(self, net, name, mac, ifs, gw=None, router=False):
        self.net, self.name, self.mac, self.ifs, self.gw, self.router = net, name, mac, ifs, gw, router
        self.arp, self.wait, self.replies, self.seen_src = {}, [], [], set()

    def send_ip(self, src, dst, typ, ident):
        net = dst.rsplit(".", 1)[0]
        vid = next((v for v, ip in self.ifs.items() if ip.rsplit(".", 1)[0] == net), "gw")
        hop = dst
        if vid == "gw":
            hop, vid = self.gw, next(iter(self.ifs))
        if hop is None:
            return
        mac = self.arp.get(hop)
        if mac is None:
            self.wait.append((hop, src, dst, typ, ident))
            req = arp.arp(opcode=1, src_mac=self.mac, src_ip=self.ifs[vid], dst_ip=hop)
            self.net.send(self.name, 0, frame(BCAST, self.mac, vid, 0x806, [req]))
            return
        self.net.send(self.name, 0, frame(mac, self.mac, vid, 0x800, [
            ipv4.ipv4(src=src, dst=dst, proto=1), icmp.icmp(typ, 0, 0, icmp.echo(ident, 1, b"x" * 32))]))

    def rx(self, port, data):
        pk, e, tag = parse(data)
        vid = tag.vid if tag else None
        if vid not in self.ifs:
            return                       # işletim sisteminde bu VLAN için arayüz yok
        self.seen_src.add(e.src)
        if e.dst not in (self.mac, BCAST):
            return
        a = pk.get_protocols(arp.arp)
        if a:
            a = a[0]
            if a.dst_ip != self.ifs[vid]:
                return
            self.arp[a.src_ip] = a.src_mac
            if a.opcode == 1:
                rep = arp.arp(opcode=2, src_mac=self.mac, src_ip=self.ifs[vid], dst_mac=a.src_mac, dst_ip=a.src_ip)
                self.net.send(self.name, 0, frame(a.src_mac, self.mac, vid, 0x806, [rep]))
            waiting, self.wait = self.wait, []
            for w in waiting:
                self.send_ip(*w[1:])
            return
        ip = pk.get_protocols(ipv4.ipv4)
        if not ip:
            return
        ip, c = ip[0], pk.get_protocols(icmp.icmp)[0]
        if ip.dst in self.ifs.values():
            if c.type == 8:
                self.send_ip(ip.dst, ip.src, 0, c.data.id)
            else:
                self.replies.append(c.data.id)
        elif self.router:
            self.send_ip(ip.src, ip.dst, c.type, c.data.id)


class Net(object):
    def __init__(self, router=True):
        self.q, self.links, self.down, self.dev = collections.deque(), {}, set(), {}
        self.cross, self.cookies, self.packet_in, self.ident = collections.Counter(), collections.Counter(), 0, 0
        # Yalnızca gözlemci bileşenler kapatılır (runtime/state.json yazılmaz); karar zinciri gerçektir.
        with mock.patch.multiple(M, RuntimeStateWriter=None, AIEventForwarder=None, DatasetCollector=None,
                                 observability=None), mock.patch.object(M.hub, "spawn", lambda *a, **k: None):
            self.ctl = M.SDNController()
        self.ctl.logger.setLevel(logging.CRITICAL)
        self.now = 1000.0
        self.ctl.recovery_agent.clock = self.ctl.stall_guard.clock = lambda: self.now
        self.ctl.stall_guard.tick()
        self.ctl.stall_guard.last_stall_s = 0.0
        for d, ports in ((S1, (4, 8, 17, 18)), (S2, (4, 6, 8, 18)), (S3, (6, 7)), (S4, (6, 7))):
            self.dev[d] = Ovs(self, d, ports)
        for n, v in (("ACC1", 10), ("ACC2", 20), ("ACC3", 30), ("ACC4", 40), ("SRV", 50)):
            self.dev[n] = EthSwitch(self, n, {0: v, 1: v, 2: v, 7: None})
        self.dev["DIST1"] = EthSwitch(self, "DIST1", {0: None, 1: None, 3: None, 7: None})
        self.dev["DIST2"] = EthSwitch(self, "DIST2", {0: None, 1: None, 2: None, 7: None})
        for i, (n, ip, sw, p) in enumerate((
                ("ADMIN1", "10.10.10.11", "ACC1", 0), ("ADMIN2", "10.10.10.12", "ACC1", 1),
                ("STAFF1", "10.10.20.11", "ACC2", 0), ("GUEST1", "10.10.30.11", "ACC3", 0),
                ("STUDENT1", "10.10.40.11", "ACC4", 0), ("STUDENT2", "10.10.40.12", "ACC4", 1),
                ("WEB", "10.10.50.10", "SRV", 0), ("DNS", "10.10.50.53", "SRV", 1), ("DB", "10.10.50.20", "SRV", 2),
                ("ALPINE1", "10.0.0.101", S1, 18), ("ALPINE2", "10.0.0.102", S2, 18)), 1):
            gw = ip.rsplit(".", 1)[0] + ".1" if ip.startswith("10.10.") else None
            self.dev[n] = Host(self, n, "00:50:79:66:68:%02x" % i, {None: ip}, gw)
            self.link((n, 0), (sw, p))
        if router:
            self.dev["ROUTER"] = Host(self, "ROUTER", "02:42:00:00:00:99",
                                      {v: "10.10.%d.1" % v for v in (10, 20, 30, 40, 50)}, router=True)
            self.link(("ROUTER", 0), ("DIST2", 2))
        for a, b in [(("ACC1", 7), ("DIST1", 0)), (("ACC4", 7), ("DIST1", 1)), (("SRV", 7), ("DIST1", 3)),
                     (("ACC2", 7), ("DIST2", 0)), (("ACC3", 7), ("DIST2", 1)),
                     (("DIST1", 7), (S1, 8)), (("DIST2", 7), (S2, 8))] + ISL:
            self.link(a, b)
        for d in (S1, S2, S3, S4):
            self.ctl._register_switch(self.dev[d])
            self.ctl.add_flow(self.dev[d], 0, P.OFPMatch(), [P.OFPActionOutput(O.OFPP_CONTROLLER)])
        for l in ISL:
            self.lldp(l, True)

    def link(self, a, b):
        self.links[a], self.links[b] = b, a

    def send(self, dev, port, data):
        a = (dev, port)
        if a in self.links and a not in self.down:
            self.cross[a] += 1
            self.q.append(self.links[a] + (data,))

    def run(self, cap=3000):
        """Kuyruk boşalana ya da cap'e kadar işler; döngü varsa False."""
        for _ in range(cap):
            if not self.q:
                return True
            dev, port, data = self.q.popleft()
            self.dev[dev].rx(port, data)
        self.q.clear()
        return False

    def lldp(self, link, up):
        f = self.ctl.link_add_handler if up else self.ctl.link_delete_handler
        for a, b in (link, link[::-1]):
            f(NS(link=NS(src=NS(dpid=a[0], port_no=a[1]), dst=NS(dpid=b[0], port_no=b[1]))))

    def ping(self, a, b):
        self.ident += 1
        src, dst = self.dev[a], self.dev[b]
        src.send_ip(next(iter(src.ifs.values())), next(iter(dst.ifs.values())), 8, self.ident)
        return self.run() and src.replies.count(self.ident) == 1

    def traffic(self, link):
        return self.cross[link[0]] + self.cross[link[1]]

    def fail(self, link):
        self.down.update(link)
        self.lldp(link, False)


SERVICES = [(c, s) for c in ("ADMIN1", "STAFF1", "STUDENT1", "STUDENT2") for s in ("WEB", "DNS", "DB")]


class CampusIntegrationTests(unittest.TestCase):
    def assertReach(self, net, pairs=SERVICES + [("ALPINE1", "ALPINE2")]):
        self.assertEqual([p for p in pairs if not net.ping(*p)], [])

    def test_services_reachable_through_backbone(self):
        n = Net()
        self.assertReach(n)
        self.assertGreater(n.traffic(MAIN), 0)
        self.assertGreater(n.cross[(S1, 8)], 0)
        self.assertGreater(n.cross[(S2, 8)], 0)

    def test_vlan_isolation(self):
        n = Net(router=False)                 # router yokken VLAN'lar arası hiçbir çerçeve geçmemeli
        for a, b in (("ADMIN1", "STAFF1"), ("STUDENT1", "WEB"), ("GUEST1", "ADMIN1"), ("STAFF1", "ALPINE1")):
            self.assertFalse(n.ping(a, b))
            self.assertEqual(len(n.q), 0)
        self.assertTrue(n.ping("ADMIN1", "ADMIN2"))      # aynı VLAN çalışır
        self.assertTrue(n.ping("ALPINE1", "ALPINE2"))    # etiketsiz SDN deney uçları çalışır
        vlan_of = {h.mac: next(iter(h.ifs.values())).rsplit(".", 1)[0] for h in n.dev.values() if isinstance(h, Host)}
        for h in n.dev.values():
            if isinstance(h, Host):
                foreign = {vlan_of[m] for m in h.seen_src} - {vlan_of[h.mac]}
                self.assertEqual(foreign, set(), h.name)

    def test_failover_then_failback(self):
        n = Net()
        self.assertReach(n)
        n.fail(MAIN)
        self.assertEqual(len(n.ctl.recovery_agent._sessions), 1)
        n.cross.clear()
        n.cookies.clear()
        self.assertReach(n)
        self.assertEqual(n.traffic(MAIN), 0)
        for l in ISL[1:]:
            self.assertGreater(n.traffic(l), 0)
        self.assertGreater(n.cookies[M.RECOVERY_FLOW_COOKIE], 0)
        n.down.clear()
        n.lldp(MAIN, True)
        n.now += 11
        n.ctl.recovery_agent.on_tick()
        self.assertEqual(n.ctl.recovery_agent._sessions, {})
        self.assertFalse([f for d in (S1, S2, S3, S4) for f in n.dev[d].flows if f[3] == M.RECOVERY_FLOW_COOKIE])
        n.cross.clear()
        self.assertReach(n)
        self.assertGreater(n.traffic(MAIN), 0)
        self.assertEqual(n.traffic(ISL[3]), 0)

    def test_no_loop_between_resume_and_lldp_rediscovery(self):
        n = Net()
        self.assertReach(n)
        n.fail(MAIN)
        n.down.clear()                        # kablo geri geldi, LLDP henüz görmedi
        n.dev["ADMIN1"].arp.clear()
        before = n.packet_in
        self.assertTrue(n.ping("ADMIN1", "WEB"), "geçici L2 döngüsü")
        self.assertLess(n.packet_in - before, 20)


if __name__ == "__main__":
    unittest.main()
