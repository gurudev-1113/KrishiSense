"""
KrishiSense - Client-Side Performance & History Dashboard
=========================================================
Provides:
1. All-in-one personal farming performance overview (Price forecasts, Crop consultations, Leaf disease diagnostics, IoT sensors).
2. Date-based activity timeline and history storage.
3. Interactive inspection of exact inputs and outputs when any history item or date is clicked.
4. Robust multi-criteria filtering by Date, Module, and Keyword Search.
"""

import os
import json
import sqlite3
from datetime import datetime, timedelta
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for

client_dashboard_bp = Blueprint("client_dashboard", __name__)

from db import get_connection

USER_DB_PATH = "users.db"
TELEMETRY_DB = "telemetry.db"
PRICES_DB = "prices.db"

def get_db(db_path):
    return get_connection(db_path, timeout=30.0)

def get_user_avatar(username):
    if not username or str(username).lower() == "guest":
        return "/static/img/default-avatar.png"
    try:
        conn = get_db(USER_DB_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT profile_image FROM users WHERE LOWER(username) = LOWER(?)", (str(username),))
        row = cursor.fetchone()
        conn.close()
        if row and row["profile_image"]:
            return row["profile_image"]
    except Exception:
        pass
    return "/static/img/default-avatar.png"

def get_user_district(username):
    """Resolve the user's farming district from recent activity or market mapping."""
    market_to_district = {
        "puttur": "Dakshina Kannada",
        "mangalore": "Dakshina Kannada",
        "bantwal": "Dakshina Kannada",
        "belthangady": "Dakshina Kannada",
        "moodbidri": "Dakshina Kannada",
        "sullia": "Dakshina Kannada",
        "uppinangady": "Dakshina Kannada",
        "udupi": "Udupi",
        "kundapura": "Udupi",
        "mysuru": "Mysuru",
        "mysore": "Mysuru",
        "mandya": "Mandya",
        "hassan": "Hassan",
        "kodagu": "Kodagu",
        "madikeri": "Kodagu",
        "chikkamagaluru": "Chikkamagaluru",
        "shivamogga": "Shivamogga",
        "shimoga": "Shivamogga",
        "bengaluru": "Bengaluru Urban",
        "bangalore": "Bengaluru Urban",
        "tumakuru": "Tumakuru",
        "belagavi": "Belagavi",
        "dharwad": "Dharwad",
        "hubballi": "Dharwad",
        "kalaburagi": "Kalaburagi",
        "raichur": "Raichur",
        "ballari": "Ballari",
        "davanagere": "Davanagere",
        "kolar": "Kolar",
        "chitradurga": "Chitradurga",
    }
    try:
        conn = get_db(USER_DB_PATH)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT description, meta_json FROM user_activities
            WHERE LOWER(username) = LOWER(?)
            ORDER BY id DESC LIMIT 25
        """, (str(username or "guest"),))
        rows = cursor.fetchall()
        conn.close()
        for r in rows:
            meta_str = r["meta_json"] or ""
            if meta_str:
                try:
                    meta = json.loads(meta_str)
                    if meta.get("district"):
                        return str(meta["district"])
                    mkt = str(meta.get("market") or "").strip().lower()
                    if mkt in market_to_district:
                        return market_to_district[mkt]
                except Exception:
                    pass
            desc_low = str(r["description"] or "").lower()
            for k, dist in market_to_district.items():
                if k in desc_low:
                    return dist
    except Exception:
        pass
    return "Dakshina Kannada"


def get_user_info(username):
    try:
        conn = get_db(USER_DB_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT id, username, email, created_at, last_login, profile_image FROM users WHERE LOWER(username) = LOWER(?)", (str(username),))
        row = cursor.fetchone()
        conn.close()
        if row:
            return dict(row)
    except Exception:
        pass
    return {
        "username": username or "Farmer",
        "email": "",
        "created_at": datetime.now().strftime("%Y-%m-%d"),
        "profile_image": "/static/img/default-avatar.png"
    }

def format_relative_date(date_str):
    """Convert YYYY-MM-DD or timestamp to friendly string"""
    if not date_str:
        return "Unknown"
    try:
        if " " in date_str:
            d_part = date_str.split(" ")[0]
        else:
            d_part = date_str
        dt = datetime.strptime(d_part, "%Y-%m-%d").date()
        today = datetime.now().date()
        diff = (today - dt).days
        if diff == 0:
            return "Today"
        elif diff == 1:
            return "Yesterday"
        elif diff < 7:
            return f"{diff} days ago"
        else:
            return dt.strftime("%b %d, %Y")
    except Exception:
        return str(date_str)

def classify_activity(act_type, page, desc, details, meta_str=""):
    """
    Robust classification of activities into canonical modules:
    'price', 'crop', 'leaf', 'telemetry', 'profile', 'general'.
    Handles both structured records and legacy activity rows.
    """
    act = (act_type or "").lower()
    pg = (page or "").lower()
    d = (desc or "").lower()
    det = (details or "").lower()
    m = (meta_str or "").lower()

    if (
        any(k in act for k in ["price", "forecast", "predict"]) or
        pg in ["/dashboard", "/insights", "/model-comparison"] or
        any(k in d for k in ["price", "forecast", "mandi", "modal", "predicted"]) or
        "price" in m or "forecast" in m or "modal" in m
    ):
        return "price"
    elif (
        "crop" in act or
        pg == "/crop" or
        "crop" in d or
        "advisor" in d or
        "crop" in m or
        "soil" in d
    ):
        return "crop"
    elif (
        any(k in act for k in ["leaf", "disease"]) or
        pg == "/disease" or
        any(k in d for k in ["leaf", "disease", "scan", "diagnos"]) or
        "leaf" in m or "disease" in m
    ):
        return "leaf"
    elif (
        any(k in act for k in ["sensor", "telemetry", "alert"]) or
        pg == "/telemetry" or
        any(k in d for k in ["sensor", "telemetry", "reading", "moisture"]) or
        "telemetry" in m or "sensor" in m
    ):
        return "telemetry"
    elif any(k in act for k in ["login", "register", "profile", "logout"]):
        return "profile"
    else:
        return "general"

def get_client_performance(username):
    """
    Computes an all-in-one summary of everything the user has done
    across all modules: Price DSS, Crop Advisor, Leaf Scan, and Telemetry.
    """
    user_str = str(username or "guest").lower()
    stats = {
        "total_activities": 0,
        "smart_score": 50,
        "score_title": "Active Farm Manager",
        "score_desc": "Consistent app activity keeps your farm productivity high and risks low.",
        "days_active": 0,
        "price_stats": {
            "total": 0,
            "sell_count": 0,
            "store_count": 0,
            "wait_count": 0,
            "top_commodity": "None yet",
            "top_market": "None yet",
            "avg_predicted_price": 0,
            "recent": []
        },
        "crop_stats": {
            "total": 0,
            "top_crops": [],
            "avg_n": 0,
            "avg_p": 0,
            "avg_k": 0,
            "avg_ph": 0,
            "recent": []
        },
        "leaf_stats": {
            "total": 0,
            "healthy_count": 0,
            "infected_count": 0,
            "health_ratio": 100,
            "top_diseases": [],
            "recent": []
        },
        "telemetry_stats": {
            "total_checks": 0,
            "latest_reading": None,
            "active_alerts": 0
        },
        "activity_trend": [],
        "module_breakdown": {
            "price": 0,
            "crop": 0,
            "leaf": 0,
            "telemetry": 0,
            "profile": 0,
            "general": 0
        }
    }

    try:
        conn = get_db(USER_DB_PATH)
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, action_type, description, details, page, profile_image, meta_json, created_at
            FROM user_activities
            WHERE LOWER(username) = LOWER(?) OR (LOWER(?) = 'admin' AND username = 'admin')
            ORDER BY id DESC
        """, (user_str, user_str))
        rows = cursor.fetchall()
        conn.close()

        stats["total_activities"] = len(rows)

        active_dates = set()
        commodity_counts = {}
        market_counts = {}
        crop_counts = {}
        disease_counts = {}
        total_price_sum = 0
        price_pred_count = 0
        n_vals, p_vals, k_vals, ph_vals = [], [], [], []

        today = datetime.now().date()
        date_counts = {(today - timedelta(days=i)).strftime("%Y-%m-%d"): 0 for i in range(13, -1, -1)}

        for r in rows:
            act_type = r["action_type"] or ""
            dt_str = str(r["created_at"] or "")
            page = r["page"] or ""
            desc = r["description"] or ""
            details = r["details"] or ""
            meta_str = r["meta_json"] or ""

            if dt_str:
                d_key = dt_str.split(" ")[0] if " " in dt_str else dt_str
                active_dates.add(d_key)
                if d_key in date_counts:
                    date_counts[d_key] += 1

            meta = {}
            if meta_str:
                try:
                    meta = json.loads(meta_str)
                except Exception:
                    pass

            category = classify_activity(act_type, page, desc, details, meta_str)
            stats["module_breakdown"][category] = stats["module_breakdown"].get(category, 0) + 1

            if category == "price":
                stats["price_stats"]["total"] += 1
                rec = (meta.get("recommendation") or meta.get("action") or "").upper()
                if not rec:
                    if "SELL" in details.upper(): rec = "SELL"
                    elif "STORE" in details.upper(): rec = "STORE"
                    else: rec = "WAIT"

                if rec == "SELL": stats["price_stats"]["sell_count"] += 1
                elif rec == "STORE": stats["price_stats"]["store_count"] += 1
                elif rec in ("WAIT", "HOLD"): stats["price_stats"]["wait_count"] += 1

                comm = meta.get("commodity")
                mkt = meta.get("market")
                pred_price = meta.get("predicted_price")

                if not comm and "Predicted " in desc:
                    try:
                        part = desc.split("Predicted ")[1].split(":")[0]
                        if "@" in part:
                            comm, mkt = [p.strip() for p in part.split("@", 1)]
                    except Exception:
                        pass

                if comm: commodity_counts[comm] = commodity_counts.get(comm, 0) + 1
                if mkt: market_counts[mkt] = market_counts.get(mkt, 0) + 1
                if pred_price:
                    try:
                        total_price_sum += float(pred_price)
                        price_pred_count += 1
                    except Exception:
                        pass

                if len(stats["price_stats"]["recent"]) < 5:
                    stats["price_stats"]["recent"].append({
                        "id": r["id"],
                        "commodity": comm or "Crop",
                        "market": mkt or "Mandi",
                        "predicted_price": pred_price,
                        "recommendation": rec or "WAIT",
                        "date": dt_str,
                        "friendly_date": format_relative_date(dt_str)
                    })

            elif category == "crop":
                stats["crop_stats"]["total"] += 1
                top_crop = meta.get("top_crop")
                if not top_crop and "Recommended Crop: " in desc:
                    top_crop = desc.split("Recommended Crop: ")[1].strip()

                if top_crop:
                    crop_counts[top_crop] = crop_counts.get(top_crop, 0) + 1

                inputs = meta.get("inputs") or {}
                if inputs:
                    if "N" in inputs: n_vals.append(float(inputs["N"]))
                    if "P" in inputs: p_vals.append(float(inputs["P"]))
                    if "K" in inputs: k_vals.append(float(inputs["K"]))
                    if "ph" in inputs: ph_vals.append(float(inputs["ph"]))

                if len(stats["crop_stats"]["recent"]) < 5:
                    stats["crop_stats"]["recent"].append({
                        "id": r["id"],
                        "crop": top_crop or "Crop",
                        "top3": meta.get("top3", []),
                        "advisor_type": meta.get("advisor_type", "scientific"),
                        "date": dt_str,
                        "friendly_date": format_relative_date(dt_str)
                    })

            elif category == "leaf":
                stats["leaf_stats"]["total"] += 1
                is_healthy = meta.get("is_healthy")
                if is_healthy is None:
                    is_healthy = "Healthy" in details

                if is_healthy:
                    stats["leaf_stats"]["healthy_count"] += 1
                else:
                    stats["leaf_stats"]["infected_count"] += 1

                pred_class = meta.get("predicted_class")
                if not pred_class and "Diagnosis: " in desc:
                    pred_class = desc.split("Diagnosis: ")[1].strip()

                if pred_class and "healthy" not in pred_class.lower():
                    disease_counts[pred_class] = disease_counts.get(pred_class, 0) + 1

                if len(stats["leaf_stats"]["recent"]) < 5:
                    stats["leaf_stats"]["recent"].append({
                        "id": r["id"],
                        "diagnosis": pred_class or "Plant",
                        "is_healthy": is_healthy,
                        "confidence": meta.get("confidence_pct") or meta.get("confidence"),
                        "image_path": meta.get("image_path") or meta.get("image_url"),
                        "date": dt_str,
                        "friendly_date": format_relative_date(dt_str)
                    })

            elif category == "telemetry":
                stats["telemetry_stats"]["total_checks"] += 1

        stats["days_active"] = len(active_dates)

        if commodity_counts:
            stats["price_stats"]["top_commodity"] = max(commodity_counts, key=commodity_counts.get)
        if market_counts:
            stats["price_stats"]["top_market"] = max(market_counts, key=market_counts.get)
        if price_pred_count > 0:
            stats["price_stats"]["avg_predicted_price"] = round(total_price_sum / price_pred_count, 2)

        if crop_counts:
            sorted_crops = sorted(crop_counts.items(), key=lambda x: x[1], reverse=True)[:5]
            stats["crop_stats"]["top_crops"] = [{"name": c[0], "count": c[1]} for c in sorted_crops]

        if n_vals: stats["crop_stats"]["avg_n"] = round(sum(n_vals) / len(n_vals), 1)
        if p_vals: stats["crop_stats"]["avg_p"] = round(sum(p_vals) / len(p_vals), 1)
        if k_vals: stats["crop_stats"]["avg_k"] = round(sum(k_vals) / len(k_vals), 1)
        if ph_vals: stats["crop_stats"]["avg_ph"] = round(sum(ph_vals) / len(ph_vals), 2)

        tot_leaves = stats["leaf_stats"]["total"]
        if tot_leaves > 0:
            stats["leaf_stats"]["health_ratio"] = round((stats["leaf_stats"]["healthy_count"] / tot_leaves) * 100, 1)

        if disease_counts:
            sorted_dis = sorted(disease_counts.items(), key=lambda x: x[1], reverse=True)[:5]
            stats["leaf_stats"]["top_diseases"] = [{"name": d[0], "count": d[1]} for d in sorted_dis]

        stats["activity_trend"] = [{"date": k, "count": v} for k, v in date_counts.items()]

        try:
            if os.path.exists(TELEMETRY_DB):
                tconn = get_db(TELEMETRY_DB)
                tcur = tconn.cursor()
                trow = tcur.execute("SELECT * FROM readings ORDER BY id DESC LIMIT 1").fetchone()
                if trow:
                    stats["telemetry_stats"]["latest_reading"] = dict(trow)
                arow = tcur.execute("SELECT COUNT(*) as cnt FROM alerts WHERE ts_cleared IS NULL").fetchone()
                if arow:
                    stats["telemetry_stats"]["active_alerts"] = arow["cnt"]
                tconn.close()
        except Exception:
            pass

        score = 45
        if stats["price_stats"]["total"] > 0:
            score += min(18, stats["price_stats"]["total"] * 4)
        if stats["crop_stats"]["total"] > 0:
            score += min(15, stats["crop_stats"]["total"] * 4)
        if stats["leaf_stats"]["total"] > 0:
            score += min(15, stats["leaf_stats"]["total"] * 4)
        if stats["telemetry_stats"]["total_checks"] > 0 or stats["telemetry_stats"]["latest_reading"]:
            score += 10
        if stats["days_active"] >= 3:
            score += 5

        score = min(98, score)
        stats["smart_score"] = score

        if score >= 85:
            stats["score_title"] = "🌟 Master Agri-Innovator"
            stats["score_desc"] = "Outstanding! You consistently forecast prices, analyze soil nutrients, and protect crops with AI scans."
        elif score >= 70:
            stats["score_title"] = "🌾 Advanced Smart Farmer"
            stats["score_desc"] = "Excellent farm management! Regularly verifying prices and crop health keeps your yield profitable."
        elif score >= 55:
            stats["score_title"] = "🌱 Active Farm Manager"
            stats["score_desc"] = "Good start! Try checking mandi price forecasts before harvest to boost your net income."
        else:
            stats["score_title"] = "🚜 Farm Explorer"
            stats["score_desc"] = "Get started by running a Crop Recommendation or Price Forecast to unlock farm intelligence insights."

    except Exception as e:
        print(f"[client_dashboard] Stats error: {e}")

    return stats


def extract_date_str(dt_str):
    if not dt_str:
        return ""
    s = str(dt_str).strip()
    try:
        from datetime import timezone
        clean = s[:-1] + "+00:00" if s.endswith("Z") else s
        if len(clean) >= 19:
            dt = datetime.fromisoformat(clean[:19])
            dt_ist = dt.replace(tzinfo=timezone.utc).astimezone(timezone(timedelta(hours=5, minutes=30)))
            return dt_ist.strftime("%Y-%m-%d")
    except Exception:
        pass
    if " " in s:
        return s.split(" ")[0]
    if "T" in s:
        return s.split("T")[0]
    return s[:10]

def get_client_history(username, date_filter=None, module_filter=None, search_term=None, limit=1000):
    """
    Fetches user activity history grouped by dates, with rich metadata parsed for instant detail view.
    Filters accurately across all modules, dates, and search terms.
    Also provides pre-calculated date counts per module for dynamic UI filtering.
    """
    user_str = str(username or "guest").lower()
    items = []
    module_counts = {
        "all": 0,
        "price": 0,
        "crop": 0,
        "leaf": 0,
        "telemetry": 0,
        "profile": 0,
        "general": 0
    }
    dates_by_module_map = {
        "all": {},
        "price": {},
        "crop": {},
        "leaf": {},
        "telemetry": {},
        "profile": {},
        "general": {}
    }

    # Normalize filters
    if date_filter and str(date_filter).strip().lower() in ("all", "none", "", "null"):
        date_filter = None
    elif date_filter:
        date_filter = str(date_filter).strip()

    if module_filter and str(module_filter).strip().lower() in ("all", "none", "", "null"):
        module_filter = None
    elif module_filter:
        mf = str(module_filter).strip().lower()
        alias_map = {
            "crops": "crop", "crop": "crop",
            "prices": "price", "price": "price",
            "leaves": "leaf", "leaf": "leaf", "disease": "leaf", "diseases": "leaf",
            "sensors": "telemetry", "sensor": "telemetry", "telemetry": "telemetry",
            "profile": "profile", "account": "profile", "auth": "profile",
            "general": "general"
        }
        module_filter = alias_map.get(mf, mf)

    if search_term:
        search_term = str(search_term).strip().lower()
        if not search_term:
            search_term = None

    try:
        conn = get_db(USER_DB_PATH)
        cursor = conn.cursor()

        # Query all records for user to compute dates and categories reliably
        cursor.execute("""
            SELECT id, username, action_type, description, details, page, profile_image, meta_json, created_at
            FROM user_activities
            WHERE LOWER(username) = LOWER(?) OR (LOWER(?) = 'admin' AND username = 'admin')
            ORDER BY id DESC
        """, (user_str, user_str))
        all_user_rows = cursor.fetchall()
        conn.close()

        classified_rows = []

        for r in all_user_rows:
            act_type = r["action_type"] or ""
            dt_str = str(r["created_at"] or "")
            page = r["page"] or ""
            desc = r["description"] or ""
            details = r["details"] or ""
            meta_str = r["meta_json"] or ""

            date_part = extract_date_str(dt_str)
            cat = classify_activity(act_type, page, desc, details, meta_str)

            module_counts[cat] = module_counts.get(cat, 0) + 1
            module_counts["all"] += 1

            if date_part:
                dates_by_module_map["all"][date_part] = dates_by_module_map["all"].get(date_part, 0) + 1
                if cat in dates_by_module_map:
                    dates_by_module_map[cat][date_part] = dates_by_module_map[cat].get(date_part, 0) + 1

            classified_rows.append({
                "row": r,
                "category": cat,
                "date_part": date_part
            })

        # Apply filtering
        for entry in classified_rows:
            r = entry["row"]
            cat = entry["category"]
            date_part = entry["date_part"]

            # Date Filter
            if date_filter:
                if date_part != date_filter:
                    continue

            # Module Filter
            if module_filter:
                if cat != module_filter:
                    continue

            # Search Term Filter
            if search_term:
                desc_text = (r["description"] or "").lower()
                det_text = (r["details"] or "").lower()
                meta_text = (r["meta_json"] or "").lower()
                page_text = (r["page"] or "").lower()
                if search_term not in desc_text and search_term not in det_text and search_term not in meta_text and search_term not in page_text:
                    continue

            meta = {}
            if r["meta_json"]:
                try:
                    meta = json.loads(r["meta_json"])
                except Exception:
                    pass

            dt_str = str(r["created_at"] or "")
            time_part = dt_str.split(" ")[1] if " " in dt_str else ""
            if time_part:
                try:
                    t_dt = datetime.strptime(time_part[:5], "%H:%M")
                    time_part = t_dt.strftime("%I:%M %p")
                except Exception:
                    pass

            # Badge, icon and visual styling
            icon = "fa-circle-info"
            icon_color = "#64748b"
            badge_text = "Activity"
            badge_class = "badge-neutral"
            headline = r["description"] or "User Action"

            if cat == "price":
                icon = "fa-chart-pie"
                icon_color = "#f59e0b"
                action_badge = meta.get("recommendation") or meta.get("action")
                if not action_badge:
                    d_upper = (r["details"] or "").upper()
                    if "SELL" in d_upper: action_badge = "SELL"
                    elif "STORE" in d_upper: action_badge = "STORE"
                    else: action_badge = "WAIT"

                badge_text = f"Price · {action_badge}"
                if action_badge == "SELL": badge_class = "badge-sell"
                elif action_badge == "STORE": badge_class = "badge-store"
                else: badge_class = "badge-wait"

            elif cat == "crop":
                icon = "fa-seedling"
                icon_color = "#10b981"
                top_crop = meta.get("top_crop")
                badge_text = f"Crop · {top_crop or 'Advised'}"
                badge_class = "badge-crop"

            elif cat == "leaf":
                icon = "fa-leaf"
                icon_color = "#059669"
                is_healthy = meta.get("is_healthy", False)
                if is_healthy:
                    badge_text = "Leaf · Healthy"
                    badge_class = "badge-healthy"
                else:
                    badge_text = "Leaf · Diseased"
                    badge_class = "badge-diseased"

            elif cat == "telemetry":
                icon = "fa-tower-broadcast"
                icon_color = "#0284c7"
                badge_text = "Sensors · Live"
                badge_class = "badge-sensor"

            elif cat == "profile":
                icon = "fa-user-check"
                icon_color = "#6366f1"
                badge_text = "Account"
                badge_class = "badge-profile"

            items.append({
                "id": r["id"],
                "action_type": r["action_type"] or "",
                "category": cat,
                "description": headline,
                "details": r["details"],
                "page": r["page"],
                "created_at": dt_str,
                "date": date_part,
                "friendly_date": format_relative_date(date_part),
                "time": time_part,
                "icon": icon,
                "icon_color": icon_color,
                "badge_text": badge_text,
                "badge_class": badge_class,
                "meta": meta
            })

            if len(items) >= limit:
                break

    except Exception as e:
        print(f"[client_dashboard] History error: {e}")

    # Build dates_by_module with friendly dates
    dates_by_module = {}
    for mod, d_map in dates_by_module_map.items():
        dates_by_module[mod] = [
            {
                "date": d_str,
                "friendly_date": format_relative_date(d_str),
                "count": cnt
            }
            for d_str, cnt in sorted(d_map.items(), key=lambda x: x[0], reverse=True)
        ]

    available_dates = dates_by_module.get("all", [])

    # Group by date for frontend rendering
    grouped_by_date = {}
    for it in items:
        d = it["date"]
        if d not in grouped_by_date:
            grouped_by_date[d] = {
                "date": d,
                "friendly_date": it["friendly_date"],
                "activities": []
            }
        grouped_by_date[d]["activities"].append(it)

    return {
        "items": items,
        "grouped": list(grouped_by_date.values()),
        "available_dates": available_dates,
        "dates_by_module": dates_by_module,
        "module_counts": module_counts,
        "total": len(items)
    }

# ============================================================
# Routes
# ============================================================

@client_dashboard_bp.route("/client-dashboard")
@client_dashboard_bp.route("/my-dashboard")
@client_dashboard_bp.route("/farmer-dashboard")
def client_dashboard():
    """Client / Farmer Performance and History Dashboard"""
    if "user_id" not in session:
        return redirect(url_for("login"))

    username = session.get("username", "Farmer")
    profile_image = session.get("profile_image") or get_user_avatar(username)
    user_info = get_user_info(username)
    user_district = get_user_district(username)
    is_agristore_operator = False
    try:
        from blueprints.warehouse_module import _is_warehouse_operator, _resolve_user_id
        uid = _resolve_user_id(session.get("user_id"))
        if uid is not None:
            is_agristore_operator = _is_warehouse_operator(uid)
    except Exception:
        is_agristore_operator = False

    return render_template(
        "client_dashboard.html",
        username=username,
        profile_image=profile_image,
        user_info=user_info,
        user_district=user_district,
        is_agristore_operator=is_agristore_operator,
    )

@client_dashboard_bp.route("/api/client/stats")
def api_client_stats():
    """Returns aggregated performance KPIs for the logged-in client"""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    username = session.get("username", "Farmer")
    stats = get_client_performance(username)
    return jsonify(stats)

@client_dashboard_bp.route("/api/client/history")
def api_client_history():
    """Returns date-based history with filtering and search"""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    username = session.get("username", "Farmer")
    date_filter = request.args.get("date")
    module_filter = request.args.get("module")
    search_term = request.args.get("search")
    limit = int(request.args.get("limit", 1000))

    history_data = get_client_history(
        username=username,
        date_filter=date_filter,
        module_filter=module_filter,
        search_term=search_term,
        limit=limit
    )
    return jsonify(history_data)

@client_dashboard_bp.route("/api/client/history/<int:activity_id>")
def api_client_activity_detail(activity_id):
    """Fetches full granular inputs and outputs for a single clicked history record"""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    username = str(session.get("username", "Farmer")).lower()
    try:
        conn = get_db(USER_DB_PATH)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, username, action_type, description, details, page, profile_image, meta_json, created_at
            FROM user_activities
            WHERE id = ? AND (LOWER(username) = LOWER(?) OR (LOWER(?) = 'admin' AND username = 'admin'))
        """, (activity_id, username, username))
        row = cursor.fetchone()
        conn.close()

        if not row:
            return jsonify({"error": "Record not found"}), 404

        meta = {}
        if row["meta_json"]:
            try:
                meta = json.loads(row["meta_json"])
            except Exception:
                pass

        dt_str = str(row["created_at"] or "")
        date_part = dt_str.split(" ")[0] if " " in dt_str else dt_str
        time_part = dt_str.split(" ")[1] if " " in dt_str else ""
        if time_part:
            try:
                t_dt = datetime.strptime(time_part[:5], "%H:%M")
                time_part = t_dt.strftime("%I:%M %p")
            except Exception:
                pass

        return jsonify({
            "id": row["id"],
            "username": row["username"],
            "action_type": row["action_type"],
            "description": row["description"],
            "details": row["details"],
            "page": row["page"],
            "profile_image": row["profile_image"],
            "created_at": dt_str,
            "date": date_part,
            "friendly_date": format_relative_date(date_part),
            "time": time_part,
            "meta": meta
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@client_dashboard_bp.route("/api/client/history/<int:activity_id>", methods=["DELETE"])
def api_delete_activity(activity_id):
    """Deletes an activity record from the user's history"""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    username = str(session.get("username", "Farmer")).lower()
    try:
        conn = get_db(USER_DB_PATH)
        cursor = conn.cursor()
        cursor.execute("""
            DELETE FROM user_activities
            WHERE id = ? AND (LOWER(username) = LOWER(?) OR (LOWER(?) = 'admin' AND username = 'admin'))
        """, (activity_id, username, username))
        deleted = cursor.rowcount > 0
        conn.commit()
        conn.close()

        return jsonify({"success": deleted})
    except Exception as e:
        return jsonify({"error": str(e)}), 500
