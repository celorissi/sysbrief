import calendar
import json
import os
from datetime import datetime, timedelta, timezone
from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, jsonify, render_template, request
from collector import CACHE_PATH, collect_all

app = Flask(__name__)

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
