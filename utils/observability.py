"""
Smart SDN (GNS3) - Aşama 10: gözlemci kurulumu (olay günlüğü + bağlantı telemetrisi)

Controller `__init__` içinde TEK çağrıyla kurulur: `install(controller)`. İkisi de ortam değişkeniyle açılır
(varsayılan KAPALI; ayarlı değilse hiçbir abone/handler eklenmez, controller davranışı birebir aynıdır):

  SDN_EVENT_LOG=1            olay günlüğü (JSONL)            SDN_EVENT_LOG_PATH, SDN_EVENT_EXPERIMENT
  SDN_LINK_TELEMETRY=1       bağlantı iki-uç telemetrisi     SDN_LINK_TELEMETRY_PATH

Deney kimliği: SDN_EVENT_EXPERIMENT, yoksa SDN_DATASET_EXPERIMENT (DatasetCollector ile aynı kimlik).

ÖNEMLİ: olay günlüğü agentlardan ÖNCE abone olmalıdır (iç içe olayların sırası doğru kaydedilsin). Bu yüzden
`install` agentlar oluşturulmadan ÖNCE çağrılır. Hiçbir agent'ı, routing/recovery kuralını veya EventBus
yayınını değiştirmez.
"""

import logging

from utils.event_journal import EventJournal, hex_dpid
from utils.link_telemetry import LinkTelemetry


def _links(controller):
    out = []
    for l in list(getattr(controller, "links", {}).values()):
        out.append({"src_dpid": l["src_dpid"], "src_port": l["src_port"], "dst_dpid": l["dst_dpid"], "dst_port": l["dst_port"]})
    return out


def topology_provider(controller):
    """Salt okunur topoloji özeti (switch kimlikleri + bağlantı uç portları)."""
    def get():
        sw = sorted(hex_dpid(d) for d in list(getattr(controller, "datapaths", {}).keys()))
        links = [{"src_dpid": hex_dpid(l["src_dpid"]), "src_port": l["src_port"], "dst_dpid": hex_dpid(l["dst_dpid"]),
                  "dst_port": l["dst_port"]} for l in _links(controller)]
        return {"switches": sw, "links": links}
    return get


def lldp_provider():
    """os_ken 'switches' servisinden LLDP son alım zamanları (epoch). Servis yoksa None döner (uydurma yok)."""
    def get():
        try:
            from os_ken.base import app_manager
            sw = app_manager.lookup_service_brick("switches")
            if sw is None or not hasattr(sw, "links"):
                return None
            return {(l.src.dpid, l.src.port_no, l.dst.dpid, l.dst.port_no): ts for l, ts in list(sw.links.items())}
        except Exception:
            return None
    return get


def install(controller):
    """(journal, telemetry) döner; kapalıysa (None, None). Hata controller'ı etkilemez."""
    log = getattr(controller, "logger", None) or logging.getLogger(__name__)
    journal = telemetry = None
    try:
        journal = EventJournal.from_env(controller.event_bus, logger=log, controller_logger=log,
                                        topology_provider=topology_provider(controller))
    except Exception:
        log.exception("[OBSERVABILITY] olay günlüğü başlatılamadı (kapalı)")
    try:
        telemetry = LinkTelemetry.from_env(controller.event_bus, lambda: _links(controller),
                                           lldp_provider=lldp_provider(), logger=log)
    except Exception:
        log.exception("[OBSERVABILITY] bağlantı telemetrisi başlatılamadı (kapalı)")
    return journal, telemetry
