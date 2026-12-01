"""
Smart SDN (GNS3) - Aşama 10.5: AI Anomaly Detection Agent (yalnızca gözlem/tahmin)

* PORT_METRICS (MonitoringAgent) olaylarını dinler, 5 sn'lik ağ düzeyi pencerelere toplar ve eğitimde
  kullanılan özellik kodu (ml/realtime_features.py -> ml/features_ext.py) ile model girdisini üretir.
* NORMAL / LOAD / CONGESTION / FAILURE için olasılık ve güven değeri üretir; güven < eşik ise UNKNOWN.
* FAILURE'ı yalnızca modele bırakmaz: FailureDetectionAgent'ın doğruladığı olaylar (LINK_FAILURE,
  PORT_HEALTH_CHANGED=FAILED; LINK_UP / HEALTHY ile temizlenir) ayrı izlenir.
  - kural onaylı arıza varsa            -> assessment = FAILURE_CONFIRMED (kaynak: Failure Agent)
  - model FAILURE diyor ama onay yoksa   -> assessment = FAILURE_SUSPECTED_UNCONFIRMED (iddia edilmez)
* Sonuçları ANOMALY_PREDICTION olayı olarak yayınlar. Bu olaya abone olan başka ajan YOKTUR; ajan
  Routing/Recovery'ye hiçbir olay göndermez, akış kurmaz, durum dosyasına yazmaz.
* Model/sklearn bulunamazsa ya da herhangi bir hata olursa ajan kendini devre dışı bırakır;
  Controller'ı etkilemez (EventBus zaten subscriber hatalarını yutar, burada ayrıca yakalanır).
Varsayılan olarak Controller'a BAĞLI DEĞİLDİR (entegrasyon sonraki adımdır).
"""
import collections
import logging
import os
import sys
import time

from utils.event_bus import (PORT_METRICS, LINK_FAILURE, LINK_UP, PORT_HEALTH_CHANGED,
                             TIMER_TICK, TOPO_SWITCH_REMOVED)

ANOMALY_PREDICTION = "ANOMALY_PREDICTION"
UNKNOWN = "UNKNOWN"
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MODEL = os.path.join(_ROOT, "ml", "models", "anomaly_rf_ext_temporal.joblib")
CLASSES = ("NORMAL", "LOAD", "CONGESTION", "FAILURE")


class AnomalyDetectionAgent(object):
    def __init__(self, event_bus, logger=None, model_path=None, clock=None, threshold=None,
                 model_bundle=None):
        self.bus = event_bus
        self.logger = logger or logging.getLogger(__name__)
        self._clock = clock or time.time          # UTC epoch (PORT_METRICS'te mutlak zaman yok)
        self.enabled = False
        self.history = collections.deque(maxlen=200)
        self.last_prediction = None
        self._failed_ports = set()                 # Failure Agent: (dpid, port_no) FAILED
        self._failed_links = set()                 # Failure Agent: LINK_FAILURE ile onaylı linkler
        self.errors = 0
        try:
            self._load(model_bundle, model_path or os.environ.get("SDN_AI_MODEL") or DEFAULT_MODEL, threshold)
        except Exception as exc:                   # sklearn/model yok -> devre dışı, controller etkilenmez
            self.logger.warning("[AI] devre dışı: model yüklenemedi (%s)", exc)
            return
        self.bus.subscribe(PORT_METRICS, self.on_port_metrics)
        self.bus.subscribe(TIMER_TICK, self.on_timer_tick)
        self.bus.subscribe(LINK_FAILURE, self.on_link_failure)
        self.bus.subscribe(LINK_UP, self.on_link_up)
        self.bus.subscribe(PORT_HEALTH_CHANGED, self.on_port_health)
        self.bus.subscribe(TOPO_SWITCH_REMOVED, self.on_switch_removed)
        self.enabled = True
        self.logger.info("[AI] AnomalyDetectionAgent etkin model=%s threshold=%.2f (yalnızca gözlem)",
                         self.model_info["feature_set"], self.threshold)

    # ------------------------------------------------------------------
    def _load(self, bundle, path, threshold):
        ml_dir = os.path.join(_ROOT, "ml")
        if ml_dir not in sys.path:
            sys.path.append(ml_dir)                # sona eklenir; mevcut modülleri gölgelemez
        from realtime_features import WindowAggregator, FeatureBuilder
        if bundle is None:
            import joblib
            bundle = joblib.load(path)
        self.model = bundle["model"]
        self.classes = list(bundle["classes"])
        self.features = list(bundle["features"])
        self.threshold = float(threshold if threshold is not None else bundle["unknown_threshold"])
        self.model_info = {"feature_set": bundle["feature_set"], "n_train": bundle.get("n_train"),
                           "versions": bundle.get("versions"), "threshold": self.threshold}
        self.aggregator = WindowAggregator()
        self.builder = FeatureBuilder(bundle["feature_set"])

    # ------------------------------------------------------------------
    # Failure Agent'ın doğruladığı bilgiler (model dışı)
    # ------------------------------------------------------------------
    def on_link_failure(self, link):
        self._failed_links.add((link.get("src_dpid"), link.get("dst_dpid")))

    def on_link_up(self, link):
        self._failed_links.discard((link.get("src_dpid"), link.get("dst_dpid")))
        self._failed_links.discard((link.get("dst_dpid"), link.get("src_dpid")))

    def on_port_health(self, ev):
        key = (ev.get("dpid"), ev.get("port_no"))
        if ev.get("new_state") == "FAILED":
            self._failed_ports.add(key)
        elif ev.get("new_state") == "HEALTHY":
            self._failed_ports.discard(key)

    def on_switch_removed(self, payload):
        self._failed_ports = {k for k in self._failed_ports if k[0] != payload.get("dpid")}

    def rule_confirmed_failure(self):
        return bool(self._failed_ports or self._failed_links)

    # ------------------------------------------------------------------
    def on_port_metrics(self, m):
        try:
            for row in self.aggregator.add(m, self._clock()):
                self._predict(row)
        except Exception:
            self._fail("on_port_metrics")

    def on_timer_tick(self, _payload):
        try:
            for row in self.aggregator.close(self._clock()):
                self._predict(row)
        except Exception:
            self._fail("on_timer_tick")

    def _fail(self, where):
        self.errors += 1
        self.logger.exception("[AI] hata (%s); tahmin atlandı (hata sayısı=%d)", where, self.errors)

    def _predict(self, row):
        X, feats = self.builder.build(row)
        if feats != self.features:                 # eğitim/gerçek zaman uyumsuzluğu -> sessizce yanlış tahmin yok
            raise ValueError("özellik listesi modelle uyuşmuyor")
        proba = self.model.predict_proba(X[self.features])[0]
        probs = {k: float(p) for k, p in zip(self.classes, proba)}
        model_label = max(probs, key=probs.get)
        confidence = probs[model_label]
        label = model_label if confidence >= self.threshold else UNKNOWN
        confirmed = self.rule_confirmed_failure()
        if confirmed:
            assessment = "FAILURE_CONFIRMED"
        elif label == "FAILURE":
            assessment = "FAILURE_SUSPECTED_UNCONFIRMED"
        else:
            assessment = label
        pred = {"window_start_utc": row["window_start_utc"], "predicted_label": label,
                "model_label": model_label, "confidence": confidence, "probabilities": probs,
                "rule_confirmed_failure": confirmed, "assessment": assessment,
                "model_agrees_with_rule": (model_label == "FAILURE") == confirmed,
                "port_count": row["port_count"], "model": self.model_info["feature_set"]}
        self.last_prediction = pred
        self.history.append(pred)
        log = self.logger.warning if assessment in ("FAILURE_CONFIRMED", "FAILURE_SUSPECTED_UNCONFIRMED") else self.logger.info
        log("[AI] PREDICTION window=%s label=%s model=%s confidence=%.3f assessment=%s rule_failure=%s",
            row["window_start_utc"], label, model_label, confidence, assessment, confirmed)
        self.bus.publish(ANOMALY_PREDICTION, dict(pred))
        return pred
