"""
Module M2 -- Crop Recommender (blueprint), v2
Serves all 5 algorithms from KrishiSense_Crop_Models.zip (Random Forest,
Decision Tree, Logistic Regression, Polynomial Logistic, XGBoost) against
the same 7 inputs, with a fallback to a self-trained RandomForest.

Also serves the Regional Crop Advisor: a RandomForest trained on real
Karnataka-region agricultural data (Location, Soil type, Irrigation,
Rainfall, Temperature, Humidity -> Crop), with observed yield/price
context per crop. See train_regional_advisor.py.
"""
import os
import re
import json
import time
import threading
from concurrent.futures import ThreadPoolExecutor
import joblib
import requests
import numpy as np
import pandas as pd
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for

crop_bp = Blueprint("crop_bp", __name__)

CLIENT_MODEL_DIR = "saved_models/crop"
FALLBACK_MODEL_DIR = "saved_models"
REGIONAL_MODEL_DIR = "saved_models/regional_advisor"

MODEL_FILES = {
    "random_forest": "random_forest_crop_model.pkl",
    "decision_tree": "decision_tree_crop_model.pkl",
    "logistic_regression": "logistic_crop_model.pkl",
    "polynomial_logistic": "polynomial_logistic_crop_model.pkl",
    "xgboost": "xgboost_crop_model.pkl",
}
MODEL_LABELS = {
    "random_forest": "Random Forest",
    "decision_tree": "Decision Tree",
    "logistic_regression": "Logistic Regression",
    "polynomial_logistic": "Polynomial Logistic",
    "xgboost": "XGBoost",
}
PRIMARY_MODEL = "random_forest"

_models = {}
_features = None
_label_encoder = None
_metrics = None
_loaded = False
_load_lock = threading.Lock()
_crop_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="crop_ml")
_CROP_PRED_CACHE = {}
_CROP_CACHE_LOCK = threading.Lock()
_CROP_CACHE_TTL = 180.0


def _load():
    global _models, _features, _label_encoder, _metrics, _loaded
    if _loaded:
        return
    with _load_lock:
        if _loaded:
            return
        _loaded = True

        feat_path = os.path.join(CLIENT_MODEL_DIR, "crop_features.pkl")
        if os.path.exists(feat_path):
            _features = joblib.load(feat_path)
            le_path = os.path.join(CLIENT_MODEL_DIR, "crop_label_encoder.pkl")
            if os.path.exists(le_path):
                _label_encoder = joblib.load(le_path)

            def _load_one_crop_model(item):
                key, fname = item
                path = os.path.join(CLIENT_MODEL_DIR, fname)
                if not os.path.exists(path):
                    return key, None
                try:
                    return key, joblib.load(path)
                except ModuleNotFoundError as e:
                    print(f"[crop_module] {key} not loaded: {e}")
                    return key, None

            for key, model in _crop_executor.map(_load_one_crop_model, MODEL_FILES.items()):
                if model is not None:
                    _models[key] = model

            metrics_path = os.path.join(CLIENT_MODEL_DIR, "crop_model_metrics.json")
            if os.path.exists(metrics_path):
                with open(metrics_path) as f:
                    _metrics = json.load(f)

        if not _models:
            rf_path = os.path.join(FALLBACK_MODEL_DIR, "crop_recommender_rf.pkl")
            feat_fallback = os.path.join(FALLBACK_MODEL_DIR, "crop_recommender_features.pkl")
            if os.path.exists(rf_path) and os.path.exists(feat_fallback):
                _models["random_forest"] = joblib.load(rf_path)
                _features = joblib.load(feat_fallback)


# ------------------------------------------------------------
# Regional Crop Advisor (real Karnataka-region dataset)
# ------------------------------------------------------------
_regional_model = None
_regional_le = None
_regional_features = None
_regional_categories = None
_regional_crop_stats = None
_regional_metrics = None
_regional_loaded = False


def _load_regional():
    global _regional_model, _regional_le, _regional_features
    global _regional_categories, _regional_crop_stats, _regional_metrics, _regional_loaded
    if _regional_loaded:
        return
    _regional_loaded = True

    model_path = os.path.join(REGIONAL_MODEL_DIR, "regional_rf_model.pkl")
    if not os.path.exists(model_path):
        return

    try:
        _regional_model = joblib.load(model_path)
        _regional_le = joblib.load(os.path.join(REGIONAL_MODEL_DIR, "regional_label_encoder.pkl"))
        _regional_features = joblib.load(os.path.join(REGIONAL_MODEL_DIR, "regional_feature_columns.pkl"))
        with open(os.path.join(REGIONAL_MODEL_DIR, "regional_categories.json")) as f:
            _regional_categories = json.load(f)
        with open(os.path.join(REGIONAL_MODEL_DIR, "regional_crop_stats.json")) as f:
            _regional_crop_stats = json.load(f)
        with open(os.path.join(REGIONAL_MODEL_DIR, "regional_metrics.json")) as f:
            _regional_metrics = json.load(f)
    except Exception as e:
        print(f"[crop_module] Regional advisor not loaded: {e}")
        _regional_model = None


def _build_regional_row(location, soil_type, irrigation, rainfall, temperature, humidity):
    """One-hot encode categorical inputs to match the training feature columns."""
    row = {col: 0 for col in _regional_features}
    row["Rainfall"] = float(rainfall)
    row["Temperature"] = float(temperature)
    row["Humidity"] = float(humidity)

    soil_clean = " ".join(str(soil_type).strip().split())
    for col, value in (("Location", location), ("Soil type", soil_clean), ("Irrigation", irrigation)):
        key = f"{col}_{value}"
        if key in row:
            row[key] = 1
        # else: unseen category at inference -- leave as all-zero for that
        # group, which is the natural "unknown category" fallback for a
        # one-hot encoded RandomForest.

    return pd.DataFrame([row])[_regional_features]


def _predict_one(key, model, X):
    pred = model.predict(X)[0]
    proba_row = model.predict_proba(X)[0] if hasattr(model, "predict_proba") else None

    if isinstance(pred, (int, np.integer)) or (hasattr(pred, "dtype") and pred.dtype.kind in "iu"):
        label = _label_encoder.inverse_transform([pred])[0] if _label_encoder is not None else str(pred)
    else:
        label = pred

    confidence = float(np.max(proba_row)) if proba_row is not None else None
    return label, confidence


def _top3_from_model(key, model, X):
    proba_row = model.predict_proba(X)[0] if hasattr(model, "predict_proba") else None
    if proba_row is None:
        label, conf = _predict_one(key, model, X)
        return [{"crop": label, "confidence": round((conf or 0) * 100, 1)}]

    classes = model.classes_
    top_idx = np.argsort(proba_row)[::-1][:3]
    results = []
    for i in top_idx:
        c = classes[i]
        if isinstance(c, (int, np.integer)):
            c = _label_encoder.inverse_transform([c])[0] if _label_encoder is not None else str(c)
        results.append({"crop": c, "confidence": round(float(proba_row[i]) * 100, 1)})
    return results


@crop_bp.route("/crop", methods=["GET"])
def crop_form():
    if "user_id" not in session:
        return redirect(url_for("login"))
    _load()
    _load_regional()
    username = session.get("username", "User")
    return render_template(
        "crop_recommend.html",
        username=username,
        available_models=[MODEL_LABELS[k] for k in _models.keys()],
        regional_available=_regional_model is not None,
        regional_categories=_regional_categories or {"locations": [], "soil_types": [], "irrigation": []},
    )


def generate_gemini_crop_advisory(inputs, top_crops, advisor_type="scientific"):
    """
    Invokes Google Gemini with field inputs, live IoT telemetry, and ML predictions
    to produce personalized, practical agronomic advisory.
    """
    gemini_key = os.environ.get("GEMINI_API_KEY")
    if not gemini_key:
        return None

    # Fetch live soil moisture from telemetry if available
    live_moisture = None
    try:
        from blueprints.telemetry_module import latest_reading
        latest = latest_reading()
        if latest and latest.get("moisture_pct") is not None:
            live_moisture = latest.get("moisture_pct")
    except Exception:
        pass

    primary_crop = top_crops[0]["crop"] if top_crops else "General Agricultural Crop"
    alternatives = [c["crop"] for c in top_crops[1:3]] if len(top_crops) > 1 else []

    candidate_models = [
        os.environ.get("GEMINI_MODEL", "gemini-flash-lite-latest"),
        "gemini-flash-lite-latest",
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash-lite"
    ]
    seen_models = set()
    unique_candidates = [m for m in candidate_models if m and not (m in seen_models or seen_models.add(m))]

    if advisor_type == "scientific":
        prompt = f"""You are an elite Indian agronomist and precision farming consultant for KrishiSense.
A farmer has submitted field conditions, and our machine learning models predicted the top recommended crops.

Field & Sensor Parameters:
- Top Recommended Crop: {primary_crop}
- Alternative Suitable Crops: {', '.join(alternatives) if alternatives else 'None'}
- Soil pH: {inputs.get('ph', 'N/A')}
- Ambient Temperature: {inputs.get('temperature', 'N/A')} °C
- Relative Humidity: {inputs.get('humidity', 'N/A')} %
- Current Real-Time Soil Moisture: {f"{live_moisture:.1f}%" if live_moisture is not None else "Not available"}
- Nitrogen (N): {inputs.get('N', 'N/A')} kg/ha
- Phosphorus (P): {inputs.get('P', 'N/A')} kg/ha
- Potassium (K): {inputs.get('K', 'N/A')} kg/ha
- Expected Rainfall: {inputs.get('rainfall', 'N/A')} mm

Provide direct, actionable, practical agronomic guidance for growing {primary_crop}.
Return STRICTLY a JSON object matching this schema:
{{
  "verdict_summary": "1-2 sentences summarizing suitability and expected crop performance.",
  "soil_ph_action": "Targeted soil correction advice based on the exact pH value (e.g. if alkaline >7.5, suggest gypsum/acidifying organic compost; if acidic <6.0, suggest agricultural lime; if optimal, explain why).",
  "irrigation_advice": "Actionable watering plan considering current soil moisture level and ambient temperature.",
  "fertilizer_schedule": "Recommended basal and top-dressing fertilizer plan to balance N-P-K for {primary_crop}.",
  "climate_and_pest_alert": "Weather-driven fungal/pest risks given the temperature & humidity, with preventive organic/chemical actions."
}}"""
    else:
        prompt = f"""You are an elite Karnataka agricultural consultant for KrishiSense.
A farmer has submitted regional farm parameters, and our regional ML model predicted the top recommended crops.

Regional Farm Parameters:
- Top Recommended Crop: {primary_crop}
- Location / District: {inputs.get('location', 'Karnataka')}
- Soil Type: {inputs.get('soil_type', 'N/A')}
- Irrigation Source: {inputs.get('irrigation', 'N/A')}
- Ambient Temperature: {inputs.get('temperature', 'N/A')} °C
- Relative Humidity: {inputs.get('humidity', 'N/A')} %
- Current Real-Time Soil Moisture: {f"{live_moisture:.1f}%" if live_moisture is not None else "Not available"}
- Expected Rainfall: {inputs.get('rainfall', 'N/A')} mm

Provide direct, actionable, practical agronomic guidance for growing {primary_crop} in this region.
Return STRICTLY a JSON object matching this schema:
{{
  "verdict_summary": "1-2 sentences on regional crop viability, market demand, and yield potential.",
  "soil_ph_action": "Soil care and conditioning tailored to {inputs.get('soil_type', 'local')} soil.",
  "irrigation_advice": "Water management plan based on {inputs.get('irrigation', 'available')} irrigation and current moisture.",
  "fertilizer_schedule": "Nutrient management guidelines suited to {primary_crop}.",
  "climate_and_pest_alert": "Common regional pest/disease vectors and climate-smart safeguards."
}}"""

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "response_mime_type": "application/json",
            "temperature": 0.2
        }
    }

    for target_model in unique_candidates:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{target_model}:generateContent?key={gemini_key}"
        try:
            r = requests.post(url, json=payload, timeout=12)
            if r.status_code == 200:
                raw_text = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                if raw_text.startswith("```"):
                    raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
                    raw_text = re.sub(r"\s*```$", "", raw_text)
                return json.loads(raw_text)
            else:
                print(f"[crop_module] Gemini ({target_model}) error {r.status_code}: {r.text[:120]}")
        except Exception as e:
            print(f"[crop_module] Gemini ({target_model}) exception: {e}")

    return None


CROP_INPUT_RANGES = {
    "N": (0.0, 300.0),
    "P": (0.0, 300.0),
    "K": (0.0, 300.0),
    "temperature": (-5.0, 55.0),
    "humidity": (0.0, 100.0),
    "ph": (2.5, 10.0),
    "rainfall": (0.0, 5000.0),
}


@crop_bp.route("/api/predict-crop", methods=["POST"])
def api_predict_crop():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    _load()
    if not _models or _features is None:
        return jsonify({
            "error": "No crop model files found."
        }), 503

    data = request.get_json(silent=True) or request.form
    missing = [f for f in _features if data.get(f) in (None, "")]
    if missing:
        return jsonify({
            "error": f"Missing required input(s): {', '.join(missing)}.",
            "missing_fields": missing,
        }), 400

    try:
        row = [float(data.get(f)) for f in _features]
    except (TypeError, ValueError):
        return jsonify({"error": "All seven inputs (N, P, K, temperature, humidity, ph, rainfall) must be numeric."}), 400

    out_of_range = []
    for fname, val in zip(_features, row):
        lo, hi = CROP_INPUT_RANGES.get(fname, (-1e9, 1e9))
        if not np.isfinite(val) or val < lo or val > hi:
            out_of_range.append(f"{fname} ({val} not in [{lo}, {hi}])")
    if out_of_range:
        return jsonify({
            "error": f"Input value(s) outside validated agronomic range: {', '.join(out_of_range)}.",
            "invalid_fields": out_of_range,
        }), 400

    skip_ai = str(data.get("skip_ai", request.args.get("skip_ai", "0"))).lower() in ("1", "true", "yes")
    cache_key = (tuple(round(v, 3) for v in row), skip_ai)
    now = time.time()
    with _CROP_CACHE_LOCK:
        cached = _CROP_PRED_CACHE.get(cache_key)
        if cached and (now - cached["ts"]) < _CROP_CACHE_TTL:
            return jsonify(cached["data"])

    X = pd.DataFrame([row], columns=_features)

    def _run_model(item):
        k, model = item
        try:
            label, conf = _predict_one(k, model, X)
            return k, {
                "crop": label,
                "confidence": round((conf or 0) * 100, 1) if conf is not None else None,
            }
        except Exception as e:
            return k, {"error": str(e)}

    model_predictions = dict(_crop_executor.map(_run_model, _models.items()))

    primary_key = PRIMARY_MODEL if PRIMARY_MODEL in _models else next(iter(_models))
    top3 = _top3_from_model(primary_key, _models[primary_key], X)

    limiting = None
    primary_model = _models[primary_key]
    if hasattr(primary_model, "feature_importances_"):
        limiting = _features[int(np.argmax(primary_model.feature_importances_))]

    best_model_key, best_acc = None, -1
    if _metrics:
        for key, m in _metrics.items():
            if m.get("available") and m.get("accuracy", -1) > best_acc:
                best_acc = m["accuracy"]
                best_model_key = key

    # Log feature activity entry with user profile image
    try:
        from blueprints.assistant_module import log_activity
        rec_crop = top3[0]["crop"] if top3 else "Unknown"
        username = session.get("username", "guest")
        meta_payload = {
            "module": "crop_recommendation",
            "advisor_type": "scientific",
            "top_crop": rec_crop,
            "top3": top3,
            "inputs": dict(zip(_features, [round(float(x), 2) for x in row])),
            "limiting_factor": limiting,
            "primary_model": MODEL_LABELS.get(primary_key, primary_key)
        }
        log_activity(
            username=username,
            action_type="crop_recommendation",
            description=f"Recommended Crop: {rec_crop}",
            details=f"Top 3: {', '.join([c['crop'] for c in top3[:3]])}",
            page="/crop",
            profile_image=session.get("profile_image"),
            meta_json=meta_payload
        )
    except Exception as e:
        print(f"Could not log crop activity: {e}")

    # Generate Gemini Agronomic Advisory using live sensor context & ML top crop (skip if requested for low-network speed)
    ai_advisory = None if skip_ai else generate_gemini_crop_advisory(dict(zip(_features, row)), top3, advisor_type="scientific")

    top_conf = top3[0].get("confidence") if top3 else 0.0
    is_reliable = bool(top_conf is not None and top_conf >= 50.0)
    payload = {
        "top3": top3,
        "primary_model": MODEL_LABELS.get(primary_key, primary_key),
        "inputs": dict(zip(_features, row)),
        "limiting_parameter": limiting,
        "note": f"'{limiting}' most strongly separated this recommendation from the alternatives." if limiting else None,
        "reliable": is_reliable,
        "reliability_note": None if is_reliable else "Model confidence is below 50%; verify soil test values and local conditions.",
        "provenance": {
            "model_name": MODEL_LABELS.get(primary_key, primary_key),
            "dataset": "Crop_recommendation.csv (22 crops, 440-sample holdout test)",
            "input_features": list(_features),
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
        "model_predictions": model_predictions,
        "model_labels": MODEL_LABELS,
        "model_metrics": _metrics,
        "best_model": best_model_key,
        "ai_advisory": ai_advisory,
    }
    with _CROP_CACHE_LOCK:
        if len(_CROP_PRED_CACHE) > 128:
            _CROP_PRED_CACHE.clear()
        _CROP_PRED_CACHE[cache_key] = {"ts": now, "data": payload}

    return jsonify(payload)


@crop_bp.route("/api/crop-model-metrics")
def api_crop_model_metrics():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    _load()
    return jsonify({
        "metrics": _metrics or {},
        "labels": MODEL_LABELS,
        "loaded": list(_models.keys()),
    })


@crop_bp.route("/api/predict-regional-crop", methods=["POST"])
def api_predict_regional_crop():
    """
    Regional Crop Advisor, trained on real Karnataka-region data
    (Location, Soil type, Irrigation, Rainfall, Temperature, Humidity).
    Sensor-fed fields (Rainfall/Temperature/Humidity) are designed to be
    pre-filled from a live telemetry reading once the hardware node is
    connected -- see Module M1/M5.
    """
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    _load_regional()
    if _regional_model is None:
        return jsonify({
            "error": "Regional advisor model not found. Run train_regional_advisor.py first."
        }), 503

    data = request.get_json(silent=True) or request.form
    required = ["location", "soil_type", "irrigation", "rainfall", "temperature", "humidity"]
    missing = [f for f in required if data.get(f) in (None, "")]
    if missing:
        return jsonify({"error": f"Missing required field(s): {', '.join(missing)}"}), 400

    try:
        rainfall = float(data.get("rainfall"))
        temperature = float(data.get("temperature"))
        humidity = float(data.get("humidity"))
    except (TypeError, ValueError):
        return jsonify({"error": "Rainfall, temperature, and humidity must be numeric."}), 400

    if not (0.0 <= rainfall <= 5000.0 and -5.0 <= temperature <= 55.0 and 0.0 <= humidity <= 100.0):
        return jsonify({"error": "Rainfall (0-5000 mm), temperature (-5 to 55 °C), and humidity (0-100%) must be within realistic ranges."}), 400

    location = str(data.get("location"))
    soil_type = str(data.get("soil_type"))
    irrigation = str(data.get("irrigation"))

    X = _build_regional_row(location, soil_type, irrigation, rainfall, temperature, humidity)

    proba_row = _regional_model.predict_proba(X)[0]
    classes = _regional_model.classes_
    top_idx = np.argsort(proba_row)[::-1][:3]

    top3 = []
    for i in top_idx:
        crop_name = _regional_le.inverse_transform([classes[i]])[0]
        stats = (_regional_crop_stats or {}).get(crop_name, {})
        top3.append({
            "crop": crop_name,
            "confidence": round(float(proba_row[i]) * 100, 1),
            "avg_yield": stats.get("avg_yield"),
            "yield_range": [stats.get("min_yield"), stats.get("max_yield")],
            "avg_price": stats.get("avg_price"),
            "price_range": [stats.get("min_price"), stats.get("max_price")],
            "common_locations": stats.get("common_locations", []),
            "sample_count": stats.get("sample_count"),
        })

    limiting = None
    if hasattr(_regional_model, "feature_importances_"):
        idx = int(np.argmax(_regional_model.feature_importances_))
        limiting = _regional_features[idx]

    try:
        from blueprints.assistant_module import log_activity
        rec_crop = top3[0]["crop"] if top3 else "Unknown"
        conf = top3[0]["confidence"] if top3 else 0
        username = session.get("username", "guest")
        meta_payload = {
            "module": "crop_recommendation",
            "advisor_type": "regional",
            "location": location,
            "soil_type": soil_type,
            "irrigation": irrigation,
            "rainfall": rainfall,
            "temperature": temperature,
            "humidity": humidity,
            "top_crop": rec_crop,
            "top3": top3,
            "limiting_parameter": limiting
        }
        log_activity(
            username=username,
            action_type="crop_recommendation",
            description=f"Regional Crop Advisor: {rec_crop} ({location})",
            details=f"Soil: {soil_type}, Top: {rec_crop} ({conf}%)",
            page="/crop",
            profile_image=session.get("profile_image"),
            meta_json=meta_payload
        )
    except Exception as e:
        print(f"Could not log regional crop activity: {e}")

    regional_inputs = {
        "location": location, "soil_type": soil_type, "irrigation": irrigation,
        "rainfall": rainfall, "temperature": temperature, "humidity": humidity,
    }
    ai_advisory = generate_gemini_crop_advisory(regional_inputs, top3, advisor_type="regional")

    return jsonify({
        "top3": top3,
        "inputs": regional_inputs,
        "limiting_parameter": limiting,
        "model_metrics": _regional_metrics,
        "trained_on": (_regional_metrics or {}).get("n_samples"),
        "ai_advisory": ai_advisory,
    })


@crop_bp.route("/api/regional-categories")
def api_regional_categories():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    _load_regional()
    return jsonify(_regional_categories or {"locations": [], "soil_types": [], "irrigation": []})
