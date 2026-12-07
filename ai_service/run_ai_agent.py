#!/usr/bin/env python3
"""Aşama 10.6 - AI Agent süreci (SHADOW). ml/.venv ile çalıştırın:

    ml/.venv/bin/python ai_service/run_ai_agent.py [--socket YOL] [--model YOL] [--log YOL]

Controller'dan yalnızca gözlem olaylarını alır (utils/ai_bridge.py), AnomalyDetectionAgent ile tahmin üretir,
ANOMALY_PREDICTION'ı JSONL'e ve loga yazar. Controller'a, Routing'e, Recovery'ye hiçbir şey göndermez.
Model yüklenemezse süreç hata koduyla çıkar (Controller etkilenmez).
"""
import argparse
import logging
import os
import signal
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from utils.event_bus import EventBus
from utils.ai_bridge import AIEventReceiver, DEFAULT_SOCKET
from agents.anomaly_agent import AnomalyDetectionAgent, ANOMALY_PREDICTION, DEFAULT_LOG


def build(socket_path=None, model_path=None, log_path=None, logger=None, tick_sec=1.0, clock=None, model_kind="rf"):
    log = logger or logging.getLogger("ai_service")
    bus = EventBus(log)
    kw = {"clock": clock} if clock else {}
    if model_kind == "catboost_v4":      # isteğe bağlı SHADOW adayı; varsayılan "rf" davranışı değişmez
        from agents.anomaly_agent_v4 import AnomalyDetectionAgentV4
        agent = AnomalyDetectionAgentV4(bus, log, model_path=model_path, log_path=log_path, **kw)
    elif model_kind == "rf":
        agent = AnomalyDetectionAgent(bus, log, model_path=model_path, log_path=log_path, **kw)
    else:
        raise RuntimeError("bilinmeyen model türü: %r (rf | catboost_v4)" % model_kind)
    if not agent.enabled:
        raise RuntimeError("AI Agent etkinleşmedi (model/sklearn yüklenemedi)")
    return bus, agent, AIEventReceiver(bus, path=socket_path, logger=log, tick_sec=tick_sec)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--socket", default=os.environ.get("SDN_AI_SOCKET") or DEFAULT_SOCKET)
    ap.add_argument("--model", default=os.environ.get("SDN_AI_MODEL"))
    ap.add_argument("--log", default=os.environ.get("SDN_AI_LOG") or None)
    ap.add_argument("--model-kind", default=os.environ.get("SDN_AI_MODEL_KIND") or "rf", choices=["rf", "catboost_v4"])
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log = logging.getLogger("ai_service")
    try:
        if a.log is not None:
            lp = a.log
        elif a.model_kind == "rf":
            lp = DEFAULT_LOG
        else:
            from agents.anomaly_agent_v4 import DEFAULT_V4_LOG
            lp = DEFAULT_V4_LOG
        bus, agent, rx = build(a.socket, a.model, None if (lp or "").lower() == "off" else lp, log, model_kind=a.model_kind)
    except Exception as exc:
        log.error("başlatılamadı: %s", exc)
        return 2
    stop = []
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.append(1))
    log.info("[AI] SHADOW süreci hazır soket=%s (yalnızca gözlem)", a.socket)
    try:
        while not stop:
            rx.poll_once()
    finally:
        rx.close()
        log.info("[AI] kapandı: alınan=%d reddedilen=%d tahmin=%d hata=%d", rx.received, rx.rejected,
                 len(agent.history), agent.errors)
    return 0


if __name__ == "__main__":
    sys.exit(main())
