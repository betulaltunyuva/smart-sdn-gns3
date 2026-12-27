"""
Smart SDN (GNS3) - Aşama 11 hazırlığı: CatBoost v4 SHADOW AI Agent (yalnızca gözlem/tahmin)

AnomalyDetectionAgent'ın (RF) ÇEVRİMDIŞI/İSTEĞE BAĞLI kardeşidir; varsayılan davranışı DEĞİŞTİRMEZ:
  * Controller bu sınıfı kullanmaz; yalnızca ai_service/run_ai_agent.py --model-kind catboost_v4 ile ayrı SHADOW
    süreçte çalışır (SDN_AI_MODEL_KIND=catboost_v4). RF agent'ı ve dosyaları değişmedi.
  * Aynı gözlem köprüsünden yalnızca PORT_METRICS/olayları alır; Routing/Recovery/Controller'a HİÇBİR şey göndermez.
  * 49 özellik ml/live_v4_features.py ile üretilir (eğitim çekirdeğiyle aynı tanımlar; yalnız geçmiş pencereler).
  * Güvenlik: model dosyası + meta (özellik listesi/sırası, sınıf sırası, özellik sayısı, veri SHA-256) doğrulanır;
    uyuşmazlıkta ajan devre dışı kalır ve tahmin ÜRETMEZ. Geçmiş/özellik eksikse tahmin UYDURULMAZ:
    predicted_label=UNKNOWN, status=unavailable, reason=... Model hatasında ajan kendini kapatmaz ama o pencerede
    tahmin yazılmaz (errors++); mevcut sistem etkilenmez.
  * Tahminler yalnızca log + JSONL (varsayılan logs/ai_predictions_v4.jsonl) + ANOMALY_PREDICTION olayı olarak yazılır.
UYARI: Modelin gerçek ağda kullanılabilir olduğuna henüz karar verilmedi (bkz. ml/ASAMA10_GELISMIS_MODEL_KARSILASTIRMASI.md).
"""
import json
import logging
import math
import os
import sys
import time
from datetime import datetime, timezone

from agents.anomaly_agent import (AnomalyDetectionAgent, ANOMALY_PREDICTION, UNKNOWN, CLASSES, _ROOT)

DEFAULT_V4_MODEL = os.path.join(_ROOT, "ml", "models", "catboost_v4.cbm")
DEFAULT_V4_LOG = os.path.join(_ROOT, "logs", "ai_predictions_v4.jsonl")
DEFAULT_V4_THRESHOLD = 0.6      # ml/models/catboost_v4.shadow.json yoksa kullanılır (bkz. threshold çalışması)
MODEL_KIND = "catboost_v4"
LATE_WARN_SEC = 3.0             # bundan geç kapanan pencere için uyarı (yalnızca log)


class AnomalyDetectionAgentV4(AnomalyDetectionAgent):
    def __init__(self, event_bus, logger=None, model_path=None, clock=None, threshold=None, log_path=None,
                 model_obj=None, meta=None):
        self._model_obj, self._meta_obj = model_obj, meta          # testlerde yerine koyma için
        super(AnomalyDetectionAgentV4, self).__init__(event_bus, logger, model_path=model_path or DEFAULT_V4_MODEL,
                                                      clock=clock, threshold=threshold, model_bundle=None, log_path=log_path)

    # ------------------------------------------------------------------
    # AI Agent başlatıldığında daha önce eğitilip kaydedilen CatBoost modeli yüklenmektedir.
    def _load(self, bundle, path, threshold):
        ml_dir = os.path.join(_ROOT, "ml")
        if ml_dir not in sys.path:
            sys.path.append(ml_dir)
        from live_v4_features import LiveV4Features, load_meta
        meta = self._meta_obj
        if meta is None:
            meta_path = path[:-4] + ".meta.json" if path.endswith(".cbm") else path + ".meta.json"
            meta = load_meta(meta_path)
        model = self._model_obj
        if model is None:
            from catboost import CatBoostClassifier           # yoksa ImportError -> ajan devre dışı
            model = CatBoostClassifier()
            model.load_model(path)
        feats = list(meta["features"])
        order = list(meta.get("classes_order") or [])
        if order != list(CLASSES):
            raise ValueError("sınıf sırası uyuşmuyor: %s" % order)
        if len(feats) != int(meta.get("n_features", len(feats))) or len(set(feats)) != len(feats):
            raise ValueError("özellik listesi bozuk")
        names = list(getattr(model, "feature_names_", None) or [])
        if names != feats:
            raise ValueError("model özellik adları/sırası meta ile uyuşmuyor")
        self.model, self.features, self.classes = model, feats, list(CLASSES)
        self.threshold = float(threshold if threshold is not None else _read_threshold(path))
        self.model_info = {"feature_set": MODEL_KIND, "n_train": meta.get("n_train_rows"), "threshold": self.threshold,
                           "dataset_sha256": meta.get("dataset_sha256"), "model_sha256": meta.get("model_sha256"),
                           "n_features": len(feats), "versions": meta.get("packages")}
        self.live = LiveV4Features(feats)
        self.unavailable = 0

    # ------------------------------------------------------------------
    #Controller'dan gelen port ölçümleri AI Bridge üzerinden yapay zekâ ajanına ulaşmaktadır.
    def on_port_metrics(self, m):
        try:
            for row in self.live.add(m, self._clock()):
                self._predict(row)
        except Exception:
            self._fail("on_port_metrics")

    def on_timer_tick(self, _payload):
        try:
            for row in self.live.close(self._clock()):
                self._predict(row)
        except Exception:
            self._fail("on_timer_tick")

    # Oluşturulan özellikler CatBoost modeline aktarılmakta ve model dört farklı ağ durumu için olasılık değerleri üretmektedir.
    def _predict(self, row):
        t0 = time.perf_counter()
        confirmed = self.rule_confirmed_failure()
        base = {"window_start_utc": row["window_start_utc"], "rule_confirmed_failure": confirmed, "mode": self.mode,
                "advisory_only": True, "model": MODEL_KIND, "history_complete": row["history_complete"],
                "predicted_at_utc": datetime.fromtimestamp(self._clock(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        # Tanılama (karar/özellik değişmez): pencere kapanışı (başlangıç+5 sn) ile tahmin anı arasındaki fark. Normalde <~1 sn;
        # büyükse süreç/VM/ana makine duraklamış demektir (bkz. ml/ASAMA10_UNKNOWN_EKSIK_PENCERE_ANALIZI.md).
        bucket = row.get("bucket")
        if bucket is None:
            try:
                bucket = datetime.strptime(row["window_start_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
            except Exception:
                bucket = None
        base["emission_delay_s"] = None if bucket is None else round(self._clock() - (bucket + 5), 2)
        if base["emission_delay_s"] is not None and base["emission_delay_s"] > LATE_WARN_SEC:
            self.logger.warning("[AI-v4] GECIKMELI_PENCERE window=%s gecikme=%.1fs (veri akışı/süreç duraklamış olabilir)",
                                row["window_start_utc"], base["emission_delay_s"])
        if row["status"] != "ok":
            self.unavailable += 1
            pred = dict(base, predicted_label=UNKNOWN, model_label=None, confidence=None, probabilities=None,
                        status="unavailable", reason=row["reason"],
                        assessment="FAILURE_CONFIRMED" if confirmed else "UNAVAILABLE", model_agrees_with_rule=None,
                        inference_ms=round((time.perf_counter() - t0) * 1000, 2))
            return self._finish(pred)
        x = [[row["features"][k] for k in self.features]]
        if len(x[0]) != len(self.features):
            raise ValueError("özellik vektörü uzunluğu uyuşmuyor")
        proba = [float(p) for p in self.model.predict_proba(x)[0]]
        if len(proba) != len(self.classes) or any(math.isnan(p) for p in proba):
            raise ValueError("olasılık çıktısı geçersiz")
        probs = dict(zip(self.classes, proba))
        model_label = max(probs, key=probs.get)
        confidence = probs[model_label]
        label = model_label if confidence >= self.threshold else UNKNOWN
        if confirmed:
            assessment = "FAILURE_CONFIRMED"
        elif label == "FAILURE":
            assessment = "FAILURE_SUSPECTED_UNCONFIRMED"
        else:
            assessment = label
        pred = dict(base, predicted_label=label, model_label=model_label, confidence=confidence, probabilities=probs,
                    status="ok", reason="", assessment=assessment,
                    model_agrees_with_rule=(model_label == "FAILURE") == confirmed,
                    inference_ms=round((time.perf_counter() - t0) * 1000, 2))
        return self._finish(pred)

    def _finish(self, pred):
        self.last_prediction = pred
        self.history.append(pred)
        log = self.logger.warning if pred["assessment"] in ("FAILURE_CONFIRMED", "FAILURE_SUSPECTED_UNCONFIRMED") else self.logger.info
        log("[AI-v4] PREDICTION window=%s label=%s status=%s assessment=%s reason=%s", pred["window_start_utc"],
            pred["predicted_label"], pred["status"], pred["assessment"], pred["reason"])
        self._write_log(pred)
        self.bus.publish(ANOMALY_PREDICTION, dict(pred))
        return pred


def _read_threshold(model_path):
    p = os.path.join(os.path.dirname(model_path), "catboost_v4.shadow.json")
    try:
        return float(json.load(open(p))["unknown_threshold"])
    except Exception:
        return DEFAULT_V4_THRESHOLD
