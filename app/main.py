import calendar
import json
import os
from datetime import datetime, timedelta, timezone
from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, jsonify, render_template, request
from collector import CACHE_PATH, collect_all

app = Flask(__name__)


def _write_json_safe(target_path, payload):
    import time
    tmp_path = f"{target_path}.{os.getpid()}.tmp"
    serialized = json.dumps(payload, ensure_ascii=False, indent=2)
    with open(tmp_path, "w", encoding="utf-8") as tf:
        tf.write(serialized)
    try:
        os.replace(tmp_path, target_path)
        return
    except OSError:
        for _ in range(5):
            try:
                with open(target_path, "w", encoding="utf-8") as df:
                    df.write(serialized)
                break
            except OSError:
                time.sleep(0.1)
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass

def load_cache():
    import time
    if not os.path.exists(CACHE_PATH):
        collect_all()
    for _ in range(5):
        try:
            with open(CACHE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and data.get("weather"):
                return data
        except Exception:
            pass
        time.sleep(0.15)
    return collect_all()

@app.route("/")
def index():
    tab = request.args.get("tab", "inicio")
    data = load_cache()
    now_sp = datetime.now(timezone(timedelta(hours=-3)))
    now_utc = datetime.now(timezone.utc)

    cal = calendar.Calendar(firstweekday=6)
    month_days = cal.monthdayscalendar(now_sp.year, now_sp.month)

    time_info = {
        "date_str": now_sp.strftime("%d %B"),
        "year": now_sp.strftime("%Y"),
        "weekday": now_sp.strftime("%A"),
        "sp_time": now_sp.strftime("%H:%M"),
        "utc_time": now_utc.strftime("%H:%M"),
        "month_label": now_sp.strftime("%B %Y"),
        "month_num": now_sp.month,
        "today": now_sp.day,
        "weeks": month_days
    }
    return render_template("index.html", data=data, active_tab=tab, t=time_info)


@app.route("/favicon.ico")
def favicon_ico():
    return app.send_static_file("favicon.png")

@app.route("/api/cache")
def api_cache():
    return jsonify(load_cache())


@app.route("/api/weather/locations", methods=["POST"])
def api_add_weather_location():
    import re, requests
    from collector import CONFIG_PATH, fetch_single_location_weather

    payload = request.get_json(silent=True) or {}
    query = (payload.get("query") or "").strip()
    if not query:
        return jsonify({"error": "Informe o nome da cidade."}), 400

    results = []
    for lang in ("pt", "en"):
        try:
            geo = requests.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": query, "count": 3, "language": lang, "format": "json"},
                timeout=8,
            ).json()
            if geo.get("results"):
                results = geo["results"]
                break
        except Exception:
            continue

    if not results and "," in query:
        city_only = query.split(",")[0].strip()
        try:
            geo = requests.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city_only, "count": 3, "language": "en", "format": "json"},
                timeout=8,
            ).json()
            results = geo.get("results") or []
        except Exception:
            pass

    if not results:
        return jsonify({"error": "Cidade não encontrada."}), 404

    place = results[0]
    label = f"{place['name']}{', ' + place['admin1'] if place.get('admin1') else ''}"
    slug = re.sub(r"[^a-z0-9]+", "_", place["name"].lower()).strip("_") or "city"
    loc_id = f"{slug}_{place['id']}"
    loc_obj = {
        "id": loc_id,
        "name": label,
        "lat": place["latitude"],
        "lon": place["longitude"],
    }

    try:
        weather_entry = fetch_single_location_weather(loc_obj)
    except Exception as e:
        return jsonify({"error": f"Não foi possível obter clima para {label}: {e}"}), 502

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg_data = json.load(f)

    locs = cfg_data.get("weather_locations") or []
    if not any(x.get("id") == loc_id for x in locs):
        locs.append(loc_obj)
        cfg_data["weather_locations"] = locs
        _write_json_safe(CONFIG_PATH, cfg_data)

    cache_data = load_cache()
    w_block = cache_data.setdefault("weather", {})
    regions = w_block.setdefault("regions", {})
    regions[loc_id] = weather_entry
    _write_json_safe(CACHE_PATH, cache_data)

    return jsonify({"status": "ok", "id": loc_id, "location": loc_obj, "weather": weather_entry})


@app.route("/api/weather/locations/<loc_id>", methods=["DELETE"])
def api_delete_weather_location(loc_id):
    from collector import CONFIG_PATH

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg_data = json.load(f)

    locs = cfg_data.get("weather_locations") or []
    cache_data = load_cache()
    w_block = cache_data.get("weather") or {}
    regions = w_block.get("regions") or {}

    matched_keys = [
        k for k in regions.keys()
        if k == loc_id or k.endswith(f"_{loc_id}") or f"_{loc_id}" in k
    ]
    matches_cfg = any(
        x.get("id") == loc_id
        or str(x.get("id", "")).endswith(f"_{loc_id}")
        or f"_{loc_id}" in str(x.get("id", ""))
        for x in locs
    )

    total_items = max(len(locs), len(regions))
    if total_items <= 1:
        return jsonify({"error": "Mantenha pelo menos uma cidade cadastrada."}), 400

    if matches_cfg and len(locs) > 1:
        cfg_data["weather_locations"] = [
            x for x in locs
            if x.get("id") != loc_id
            and not str(x.get("id", "")).endswith(f"_{loc_id}")
            and f"_{loc_id}" not in str(x.get("id", ""))
        ]
        _write_json_safe(CONFIG_PATH, cfg_data)

    for k in matched_keys:
        regions.pop(k, None)

    if w_block.get("id") in matched_keys and regions:
        first_region = next(iter(regions.values()))
        cache_data["weather"] = {**first_region, "regions": regions}

    _write_json_safe(CACHE_PATH, cache_data)

    return jsonify({"status": "ok", "remaining": len(regions or cfg_data.get("weather_locations") or [])})

@app.route("/api/refresh", methods=["POST"])
def api_refresh():
    collect_all()
    return jsonify({"status": "ok"})

scheduler = BackgroundScheduler(daemon=True)
scheduler.add_job(collect_all, "interval", minutes=5, id="sysbrief_collect", replace_existing=True)
scheduler.start()



FAV_FILE_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "favorites.json")

def _load_server_favorites():
    if not os.path.exists(FAV_FILE_PATH):
        return []
    try:
        with open(FAV_FILE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []

def _save_server_favorites(items):
    os.makedirs(os.path.dirname(FAV_FILE_PATH), exist_ok=True)
    tmp = FAV_FILE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items[:200], f, ensure_ascii=False, indent=2)
    os.replace(tmp, FAV_FILE_PATH)

@app.route("/api/favorites", methods=["GET", "DELETE"])
def api_favorites():
    if request.method == "DELETE":
        _save_server_favorites([])
        return jsonify({"ok": True, "favorites": []})
    return jsonify({"favorites": _load_server_favorites()})

@app.route("/api/favorites/toggle", methods=["POST"])
def api_favorites_toggle():
    payload = request.get_json(silent=True) or {}
    link = (payload.get("link") or "").strip()
    if not link:
        return jsonify({"ok": False, "error": "link obrigatorio"}), 400
    favs = _load_server_favorites()
    idx = next((i for i, item in enumerate(favs) if item.get("link") == link), -1)
    if idx >= 0:
        favs.pop(idx)
        saved = False
    else:
        favs.insert(0, {
            "title": (payload.get("title") or "Item").strip(),
            "link": link,
            "source": (payload.get("source") or "SysBrief").strip(),
            "savedAt": payload.get("savedAt") or datetime.now().strftime("%d/%m")
        })
        saved = True
    _save_server_favorites(favs)
    return jsonify({"ok": True, "saved": saved, "favorites": favs})



SCRATCH_FILE_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "scratchpad.json")

def _load_scratchpad():
    if not os.path.exists(SCRATCH_FILE_PATH):
        return {"text": "", "updatedAt": ""}
    try:
        with open(SCRATCH_FILE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {"text": "", "updatedAt": ""}
    except Exception:
        return {"text": "", "updatedAt": ""}

def _save_scratchpad(text):
    os.makedirs(os.path.dirname(SCRATCH_FILE_PATH), exist_ok=True)
    payload = {
        "text": text,
        "updatedAt": datetime.now().strftime("%d/%m %H:%M") if text.strip() else ""
    }
    tmp = SCRATCH_FILE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, SCRATCH_FILE_PATH)
    return payload

@app.route("/api/scratchpad", methods=["GET", "POST"])
def api_scratchpad():
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        text = str(payload.get("text") or "")
        saved = _save_scratchpad(text)
        return jsonify({"ok": True, **saved})
    return jsonify(_load_scratchpad())

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8090, debug=False)
