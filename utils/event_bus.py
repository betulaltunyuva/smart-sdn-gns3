"""
Smart SDN (GNS3) - Aşama 6: hafif, process-içi EventBus

Agentlar birbirini doğrudan çağırmaz; event adına subscribe olur ve
publish edilen eventleri callback ile alır. Harici framework yoktur
(SPADE/RabbitMQ/Kafka kullanılmaz).

Teslim senkron ve FIFO sıralıdır: publish(), o event'in tüm
subscriber'larını çağırdıktan sonra döner. Bir subscriber içinden yapılan
publish (ör. Monitoring -> Failure) hemen işlenir; böylece zincir tek bir
OS-Ken handler çağrısı içinde, sıralı olarak tamamlanır.

Bir subscriber exception fırlatırsa loglanır ve diğer subscriber'lar
çalışmaya devam eder; agent hatası controller'ı durdurmaz.
"""

import logging


# ----------------------------------------------------------------------
# Event adları (tek yerde tanımlı; agentlar bunları kullanır)
# ----------------------------------------------------------------------
# Controller -> MonitoringAgent
TOPO_LINK_ADDED = "TOPO_LINK_ADDED"
TOPO_LINK_REMOVED = "TOPO_LINK_REMOVED"
# MonitoringAgent -> FailureDetectionAgent
LINK_UP = "LINK_UP"
LINK_DOWN = "LINK_DOWN"
# FailureDetectionAgent -> RoutingAgent
LINK_FAILURE = "LINK_FAILURE"
# RoutingAgent -> RecoveryAgent
RECOVERY_REQUEST = "RECOVERY_REQUEST"
# Aşama 6.2: Controller -> MonitoringAgent (periyodik OpenFlow istatistikleri)
PORT_STATUS_UPDATE = "PORT_STATUS_UPDATE"   # OFPPortDescStatsReply
PORT_STATS_UPDATE = "PORT_STATS_UPDATE"     # OFPPortStatsReply
TOPO_SWITCH_REMOVED = "TOPO_SWITCH_REMOVED"
# MonitoringAgent -> FailureDetectionAgent (Aşama 6.3)
PORT_METRICS = "PORT_METRICS"
# Aşama 6.3: FailureDetectionAgent -> RoutingAgent (Aşama 6.4); port
# sağlık durumu değişimi (HEALTHY / DEGRADED / FAILED).
PORT_HEALTH_CHANGED = "PORT_HEALTH_CHANGED"
# Aşama 6.5: Controller -> RecoveryAgent
# Host tarafı (ISL olmayan veri) porttan gelen unicast kaynak MAC:
# {"mac", "dpid", "port"}. Her PacketIn'de yayınlanır, loglanmaz.
HOST_SEEN = "HOST_SEEN"
# Controller'ın 5 sn'lik istatistik döngüsünden periyodik tetik
# (failback kararlılık süresi için; ayrı thread yok). {"now": monotonic}
TIMER_TICK = "TIMER_TICK"


class EventBus(object):
    """Event adı -> callback listesi eşlemesi tutan basit pub/sub bus."""

    def __init__(self, logger=None):
        self.logger = logger or logging.getLogger(__name__)
        # {event_name: [callback, ...]}
        self._subscribers = {}

    """EventBus içerisinde ajanlar ilgilendikleri olaylara subscribe fonksiyonu ile abone olmaktadır.
       Bir ajan yeni bir olay oluşturduğunda publish fonksiyonu ile bu olayı yayınlamaktadır. 
       EventBus ise ilgili olaya abone olan ajanların fonksiyonlarını çalıştırmaktadır.
    """

    def subscribe(self, event_name, callback):
        """callback(payload) fonksiyonunu event_name için kaydeder."""
        callbacks = self._subscribers.setdefault(event_name, [])
        if callback not in callbacks:
            callbacks.append(callback)

    def unsubscribe(self, event_name, callback):
        callbacks = self._subscribers.get(event_name, [])
        if callback in callbacks:
            callbacks.remove(callback)

    def publish(self, event_name, payload=None):
        """event_name'e abone olan tüm callback'leri payload (dict) ile
        çağırır. Çağrılan subscriber sayısını döner."""
        if payload is None:
            payload = {}
        callbacks = list(self._subscribers.get(event_name, []))
        for callback in callbacks:
            try:
                callback(payload)
            except Exception:
                self.logger.exception("EVENT_BUS subscriber hatası "
                                      "event=%s callback=%r",
                                      event_name, callback)
        return len(callbacks)
