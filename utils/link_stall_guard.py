"""
Smart SDN (GNS3) - Controller duraksaması (stall) sonrası sahte LINK_DOWN koruması

Sorun (kanıtlı, bkz. v5_fail_load_t2_20261208T094721Z): os_ken.topology.switches bir bağlantıyı, o bağlantıdan
LINK_TIMEOUT (=10 sn) boyunca LLDP işlenmezse siler (link_loop, 5 sn'de bir). Controller süreci (VM/CPU açlığı ile)
≈14 sn duraklayınca kuyruktaki LLDP paketleri işlenmeden link_loop çalıştı ve fiziksel olarak sağlam 4 bağlantının TÜMÜ
aynı milisaniyelerde silindi (LINK_DOWN/LINK_FAILURE → NO_ALTERNATIVE_PATH, RecoveryAgent oturumu geçersiz), ≈1,3 sn
sonra LLDP gelince yeniden eklendi.

Bu sınıf gerçek arıza algısını KAPATMAZ ve zaman aşımını UZATMAZ:
  * Controller kendi olay döngüsünün gecikmesini ölçer (0,5 sn'lik monotonik tik). Gecikme ≥ stall_s ise
    CONTROLLER_STALL olayı yayınlanır.
  * Duraksamadan hemen sonra (grace_s içinde) gelen bir EventLinkDelete hemen işlenmez; confirm_s (varsayılan 4 sn,
    LLDP döngüsünden uzun) boyunca ertelenir. Bu sürede silinen yönlerin HEPSİ LLDP ile yeniden görülürse bağlantı
    sağlamdır: LINK_STALL_SUPPRESSED olayı (günlükte görünür, sessiz değil) yayınlanır ve LINK_DOWN üretilmez.
    Görülmezse silme normal yoldan işlenir (gerçek arıza yalnızca ≤ confirm_s gecikir).
  * Duraksama yoksa davranış birebir eskisi gibidir (gerçek arıza gecikmesiz).
"""

import time


class LinkStallGuard(object):
    TICK_S = 0.5

    def __init__(self, apply_delete, publish=None, logger=None, clock=time.monotonic, sleep=None, spawn=None,
                 stall_s=2.5, grace_s=15.0, confirm_s=4.0):
        self.apply_delete = apply_delete          # apply_delete(direction): normal silme yolu (controller)
        self.publish = publish or (lambda name, payload: None)
        self.logger = logger
        self.clock = clock
        self.sleep = sleep
        self.spawn = spawn
        self.stall_s, self.grace_s, self.confirm_s = stall_s, grace_s, confirm_s
        self._last_tick = clock()
        self._stall_end = None
        self.last_stall_s = 0.0
        self.pending = {}                          # key -> {"deleted": set, "readded": set, "since": t, "stall_s": x}
        self.suppressed = 0
        self.confirmed = 0

    # ---- duraksama ölçümü ------------------------------------------------
    def tick(self):
        now = self.clock()
        lag = now - self._last_tick - self.TICK_S
        self._last_tick = now
        if lag >= self.stall_s:
            self._stall_end, self.last_stall_s = now, lag
            self._log("CONTROLLER_STALL lag_s=%.1f (olay döngüsü duraksadı; LLDP zaman aşımı sahte olabilir)" % lag)
            self.publish("CONTROLLER_STALL", {"lag_s": round(lag, 3)})
        return lag

    def run(self):
        while True:
            self.sleep(self.TICK_S)
            self.tick()

    def suspect(self):
        now = self.clock()
        if now - self._last_tick > self.stall_s + self.TICK_S:       # duraksama sürüyor/az önce bitti, henüz ölçülmedi
            return True
        return self._stall_end is not None and now - self._stall_end <= self.grace_s

    # ---- EventLinkDelete / EventLinkAdd araya girme -------------------------
    def on_delete(self, key, direction, link_info):
        """True: silme ertelendi (controller işlemesin). False: normal yoldan işle."""
        p = self.pending.get(key)
        if p is not None:
            p["deleted"].add(direction)
            return True
        if not self.suspect():
            return False
        stall = self.last_stall_s or (self.clock() - self._last_tick)
        self.pending[key] = {"deleted": {direction}, "readded": set(), "since": self.clock(), "stall_s": stall,
                             "info": dict(link_info or {})}
        self._log("LINK_DELETE_DEFERRED link=%s stall_s=%.1f confirm_s=%.1f (LLDP ile doğrulanacak)" % (key, stall, self.confirm_s))
        self.publish("LINK_DELETE_DEFERRED", dict(link_info or {}, stall_s=round(stall, 3)))
        if self.spawn is not None:
            self.spawn(self._wait_and_resolve, key)
        return True

    def on_add(self, key, direction):
        """True: bu ekleme ertelenmiş bir silmenin yeniden-görülmesidir (controller durumu değişmez)."""
        p = self.pending.get(key)
        if p is None or direction not in p["deleted"]:
            return False
        p["readded"].add(direction)
        return True

    def _wait_and_resolve(self, key):
        self.sleep(self.confirm_s)
        self.resolve(key)

    def resolve(self, key):
        p = self.pending.pop(key, None)
        if p is None:
            return None
        if p["deleted"] <= p["readded"]:
            self.suppressed += 1
            self._log("LINK_STALL_SUPPRESSED link=%s (LLDP duraksamadan sonra geri geldi; fiziksel arıza YOK)" % (key,))
            self.publish("LINK_STALL_SUPPRESSED", dict(p["info"], stall_s=round(p["stall_s"], 3),
                                                        deferred_s=round(self.clock() - p["since"], 3)))
            return "suppressed"
        self.confirmed += 1
        self._log("LINK_DELETE_CONFIRMED link=%s (LLDP %.1f sn içinde dönmedi; gerçek arıza olarak işleniyor)" % (key, self.confirm_s))
        for d in sorted(p["deleted"] - p["readded"]):
            self.apply_delete(d)
        return "confirmed"

    def _log(self, msg):
        if self.logger is not None:
            self.logger.warning(msg)
