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
Aşama 10.6: Controller yalnızca AnomalyDetectionAgent.from_env() çağırır. SDN_AI_AGENT ayarsız/kapalıysa
ajan hiç oluşturulmaz (varsayılan: KAPALI). Tek geçerli etkin mod "shadow"dur; başka bir değer (ör. "active")
REDDEDİLİR ve ajan kapalı kalır - müdahale eden bir mod yoktur.
  SDN_AI_AGENT=shadow          etkinleştir (1/true/on/yes de "shadow" sayılır)
  SDN_AI_MODEL=<yol>           model dosyası (varsayılan ml/models/anomaly_rf_ext_temporal.joblib)
  SDN_AI_LOG=<yol>             tahmin JSONL kaydı (varsayılan logs/ai_predictions.jsonl; "off" = yazma)
"""
import collections
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone

from utils.event_bus import (PORT_METRICS, LINK_FAILURE, LINK_UP, PORT_HEALTH_CHANGED,
                             TIMER_TICK, TOPO_SWITCH_REMOVED)

ANOMALY_PREDICTION = "ANOMALY_PREDICTION"
UNKNOWN = "UNKNOWN"
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MODEL = os.path.join(_ROOT, "ml", "models", "anomaly_rf_ext_temporal.joblib")
CLASSES = ("NORMAL", "LOAD", "CONGESTION", "FAILURE")
MODE = "shadow"
DEFAULT_LOG = os.path.join(_ROOT, "logs", "ai_predictions.jsonl")
_ON = ("1", "true", "yes", "on", "shadow")
_OFF = ("", "0", "false", "no", "off")


class AnomalyDetectionAgent(object):
    def __init__(self, event_bus, logger=None, model_path=None, clock=None, threshold=None,
                 model_bundle=None, log_path=None):
        self.bus = event_bus
        self.mode = MODE
        self.log_path = log_path
        self.log_errors = 0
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

    @classmethod
    def from_env(cls, event_bus, logger=None, environ=None, **kw):
        """SDN_AI_AGENT kapalıysa None döner (hiçbir şey kurulmaz/abone olunmaz). Etkinse ajanı döner;
        model yüklenemediyse dönen ajanın .enabled değeri False'tur (abone olmaz)."""
        env = environ if environ is not None else os.environ
        log = logger or logging.getLogger(__name__)
        val = (env.get("SDN_AI_AGENT") or "").strip().lower()
        if val in _OFF:
            return None
        if val not in _ON:
            log.warning("[AI] SDN_AI_AGENT=%r tanınmıyor; yalnızca 'shadow' desteklenir -> AI Agent KAPALI", val)
            return None
        lp = (env.get("SDN_AI_LOG") or DEFAULT_LOG).strip()
        kw.setdefault("model_path", (env.get("SDN_AI_MODEL") or "").strip() or None)
        return cls(event_bus, log, log_path=None if lp.lower() == "off" else lp, **kw)

    def status(self):
        return {"enabled": self.enabled, "mode": self.mode, "errors": self.errors,
                "log_errors": self.log_errors, "predictions": len(self.history),
                "last_prediction": self.last_prediction}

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
        # FailureDetectionAgent.on_link_up ile aynı kural: link geri geldiyse iki ucundaki portlar da sağlıklıdır.
        # Controller arıza sürerken yeniden başlarsa yeni süreç eski FAILED durumunu bilmez ve HEALTHY yayınlamaz;
        # bu temizlik olmadan ayrı süreçteki ajanın arıza bayrağı kalıcı olarak takılı kalıyordu.
        self._failed_ports.discard((link.get("src_dpid"), link.get("src_port")))
        self._failed_ports.discard((link.get("dst_dpid"), link.get("dst_port")))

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
        t0 = time.perf_counter()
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
                "port_count": row["port_count"], "model": self.model_info["feature_set"],
                "mode": self.mode, "advisory_only": True,
                "predicted_at_utc": datetime.fromtimestamp(self._clock(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "inference_ms": round((time.perf_counter() - t0) * 1000, 2)}
        self.last_prediction = pred
        self.history.append(pred)
        log = self.logger.warning if assessment in ("FAILURE_CONFIRMED", "FAILURE_SUSPECTED_UNCONFIRMED") else self.logger.info
        log("[AI] PREDICTION window=%s label=%s model=%s confidence=%.3f assessment=%s rule_failure=%s",
            row["window_start_utc"], label, model_label, confidence, assessment, confirmed)
        self._write_log(pred)
        self.bus.publish(ANOMALY_PREDICTION, dict(pred))
        return pred

    def _write_log(self, pred):
        """JSONL kaydı; hata (disk/izin) tahmini ve Controller'ı etkilemez."""
        if not self.log_path:
            return
        try:
            d = os.path.dirname(self.log_path)
            if d:
                os.makedirs(d, exist_ok=True)
            with open(self.log_path, "a") as f:
                f.write(json.dumps(pred, sort_keys=True) + "\n")
        except Exception:
            self.log_errors += 1
            if self.log_errors == 1:
                self.logger.warning("[AI] tahmin kaydı yazılamadı (%s); tahminler yalnızca EventBus/log'a gider", self.log_path)
