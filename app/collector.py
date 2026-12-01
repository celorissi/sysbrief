import unicodedata
import html
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
import feedparser
import requests
from dateutil import parser as date_parser

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
CACHE_PATH = os.path.join(BASE_DIR, "data", "cache.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, application/json, */*;q=0.8"
}

def parse_entry_time(entry):
    for field in ("published", "updated", "created"):
        val = entry.get(field)
        if val:
            try:
                dt = date_parser.parse(val)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except Exception:
                continue
    return None

def relative_age(dt):
    if not dt:
        return "recente"
    diff = datetime.now(timezone.utc) - dt
    secs = max(0, int(diff.total_seconds()))
    if secs < 3600:
        return f"{max(1, secs // 60)}m"
    if secs < 86400:
        return f"{secs // 3600}h"
    return f"{secs // 86400}d"

def is_scheduled_maintenance(title, summary=""):
    text = f"{title} {summary}".lower()
    keywords = ["scheduled maintenance", "planned maintenance", "maintenance window", "manutenção programada"]
    return any(k in text for k in keywords)

def fetch_remoteok_json(feed_cfg, max_age_hours=360, limit=25):
    resp = requests.get(feed_cfg["url"], headers=HEADERS, timeout=14)
    resp.raise_for_status()
    raw = resp.json()
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=max_age_hours) if max_age_hours else None
    out = []
    for row in raw[1:]:
        if not isinstance(row, dict) or not row.get("position"):
            continue
        company = row.get("company", "").strip()
        pos = row.get("position", "").strip()
        tags = ", ".join(row.get("tags", [])[:4])
        title = f"{company}: {pos}" if company else pos
        if tags:
            title += f" [{tags}]"
        dt = None
        if row.get("date"):
            try:
                dt = date_parser.parse(row["date"]).astimezone(timezone.utc)
            except Exception:
                pass
        if cutoff and dt and dt < cutoff:
            continue
        out.append({
            "source": feed_cfg["name"],
            "title": title,
            "link": row.get("url", "https://remoteok.com"),
            "timestamp": dt.isoformat() if dt else "",
            "age": relative_age(dt)
        })
        if len(out) >= limit:
            break
    return out

def fetch_feeds(feeds, max_age_hours=None, strict_time=False, skip_maintenance=False, limit_per_feed=8):
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=max_age_hours) if max_age_hours else None
    items = []

    for f in feeds:
        if f.get("enabled") is False:
            continue
        try:
            if f.get("type") == "remoteok_json":
                items.extend(fetch_remoteok_json(f, max_age_hours=max_age_hours or 360, limit=limit_per_feed))
                continue

            resp = requests.get(f["url"], headers=HEADERS, timeout=14)
            if resp.status_code == 403:
                proxy_url = f"https://api.rss2json.com/v1/api.json?rss_url={f['url']}"
                j = requests.get(proxy_url, timeout=14).json()
                parsed = feedparser.FeedParserDict(entries=[
                    {
                        "title": it.get("title", ""),
                        "summary": it.get("description", ""),
                        "link": it.get("link", "#"),
                        "published": it.get("pubDate", "")
                    }
                    for it in j.get("items", [])
                ])
            else:
                resp.raise_for_status()
                parsed = feedparser.parse(resp.content)

            count = 0
            for entry in parsed.entries:
                title = entry.get("title", "Sem título").strip()
                summary = re.sub(r"<[^>]+>", "", entry.get("summary", ""))[:200].strip()
                if skip_maintenance and is_scheduled_maintenance(title, summary):
                    continue

                dt = parse_entry_time(entry)
                if cutoff:
                    if strict_time and (dt is None or dt < cutoff):
                        continue
                    if not strict_time and dt is not None and dt < cutoff:
                        continue

                items.append({
                    "source": f["name"],
                    "title": title,
                    "link": entry.get("link", "#"),
                    "timestamp": dt.isoformat() if dt else "",
                    "age": relative_age(dt)
                })
                count += 1
                if count >= limit_per_feed:
                    break
        except Exception as e:
            print(f"[WARN] Feed {f['name']}: {e}")

    items.sort(key=lambda x: x["timestamp"], reverse=True)
    return items

def run_checks(items):
    out = []
    for c in items:
        t0 = time.time()
        try:
            r = requests.get(c["url"], headers=HEADERS, timeout=6)
            ms = int((time.time() - t0) * 1000)
            ok = r.status_code < 400
            out.append({"name": c["name"], "ok": ok, "status": "OK" if ok else f"HTTP {r.status_code}", "ms": ms})
        except Exception:
            out.append({"name": c["name"], "ok": False, "status": "DOWN", "ms": None})
    return out

def _fetch_metno_fallback(loc):
    lat = round(float(loc.get("lat", -23.5505)), 4)
    lon = round(float(loc.get("lon", -46.6333)), 4)
    url = f"https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={lat}&lon={lon}"
    hdrs = {"User-Agent": "SysBriefHomelab/1.0 github.com/celorissi/sysbrief"}
    resp = requests.get(url, headers=hdrs, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    series = data.get("properties", {}).get("timeseries", [])
    if not series:
        raise RuntimeError("met.no sem timeseries")

    sym_map = {
        "clearsky": "Céu Limpo",
        "fair": "Predom. Limpo",
        "partlycloudy": "Parc. Nublado",
        "cloudy": "Nublado",
        "fog": "Neblina",
        "lightrain": "Chuva Fraca",
        "rain": "Chuva",
        "heavyrain": "Chuva Forte",
        "lightrainshowers": "Pancadas Leves",
        "rainshowers": "Pancadas",
        "heavyrainshowers": "Pancadas Fortes",
        "thunderstorm": "Trovoadas",
        "rainandthunder": "Chuva e Trovoadas"
    }

    def map_sym(code):
        base = (code or "").split("_")[0]
        return sym_map.get(base, "Parc. Nublado")

    now_details = series[0].get("data", {}).get("instant", {}).get("details", {})
    now_next = series[0].get("data", {}).get("next_1_hours", {}) or series[0].get("data", {}).get("next_6_hours", {})
    now_cond = map_sym(now_next.get("summary", {}).get("symbol_code", ""))

    # Agrupa por data local (-03:00)
    by_day = {}
    bars = []
    for idx, item in enumerate(series):
        t_utc = datetime.strptime(item["time"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        t_sp = t_utc.astimezone(timezone(timedelta(hours=-3)))
        d_key = t_sp.strftime("%Y-%m-%d")
        inst = item.get("data", {}).get("instant", {}).get("details", {})
        temp = inst.get("air_temperature")
        wind = inst.get("wind_speed", 0) * 3.6
        n1 = item.get("data", {}).get("next_1_hours") or {}
        n6 = item.get("data", {}).get("next_6_hours") or {}
        precip = (n1.get("details") or {}).get("precipitation_amount")
        if precip is None:
            precip = (n6.get("details") or {}).get("precipitation_amount", 0.0)
        sym = (n1.get("summary") or {}).get("symbol_code") or (n6.get("summary") or {}).get("symbol_code") or ""

        if idx < 24 and idx % 2 == 0 and temp is not None:
            bars.append(round(temp))

        bucket = by_day.setdefault(d_key, {"temps": [], "winds": [], "precip": 0.0, "syms": []})
        if temp is not None:
            bucket["temps"].append(temp)
        bucket["winds"].append(wind)
        bucket["precip"] += float(precip or 0.0)
        if sym:
            bucket["syms"].append(sym)

    weekdays_pt = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
    forecast_days = []
    for i, (d_str, b) in enumerate(sorted(by_day.items())[:15]):
        if not b["temps"]:
            continue
        dt_obj = datetime.strptime(d_str, "%Y-%m-%d")
        day_label = f"Hoje ({dt_obj.strftime('%d/%m')})" if i == 0 else f"{weekdays_pt[dt_obj.weekday()]} ({dt_obj.strftime('%d/%m')})"
        mid_sym = b["syms"][len(b["syms"]) // 2] if b["syms"] else ""
        rain_mm = round(b["precip"], 1)
        rain_prob = min(95, int(rain_mm * 15)) if rain_mm > 0 else 5
        forecast_days.append({
            "day": day_label,
            "condition": map_sym(mid_sym),
            "min": round(min(b["temps"])),
            "max": round(max(b["temps"])),
            "rain": rain_prob,
            "rain_mm": rain_mm,
            "wind": round(max(b["winds"])) if b["winds"] else 10,
            "uv": 0,
            "sunrise": "--:--",
            "sunset": "--:--"
        })

    if len(bars) < 12:
        t_cur = round(now_details.get("air_temperature", 23))
        bars = (bars + [t_cur] * 12)[:12]

    t_val = round(now_details.get("air_temperature", 23))
    return {
        "id": loc.get("id", "sp"),
        "city": loc.get("name", "São Paulo, SP"),
        "temp": t_val,
        "feels_like": t_val,
        "humidity": int(round(now_details.get("relative_humidity", 65))),
        "wind": round(float(now_details.get("wind_speed", 3)) * 3.6),
        "condition": now_cond,
        "bars": bars,
        "rain_prob": forecast_days[0]["rain"] if forecast_days else 0,
        "rain_mm": forecast_days[0]["rain_mm"] if forecast_days else 0.0,
        "daily": forecast_days
    }

def _fetch_wttr_fallback(loc):
    lat = loc.get("lat", -23.5505)
    lon = loc.get("lon", -46.6333)
    url = f"https://wttr.in/{lat},{lon}?format=j1&lang=pt"
    resp = requests.get(url, headers=HEADERS, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    cur = (data.get("current_condition") or [{}])[0]
    if not cur:
        raise RuntimeError("wttr.in sem current_condition")
    desc_pt = ""
    if cur.get("lang_pt"):
        desc_pt = cur["lang_pt"][0].get("value", "")
    if not desc_pt and cur.get("weatherDesc"):
        desc_pt = cur["weatherDesc"][0].get("value", "Nublado")

    weekdays_pt = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
    forecast_days = []
    bars = []
    for i, day_obj in enumerate(data.get("weather") or []):
        d_str = day_obj.get("date", "")
        try:
            dt_obj = datetime.strptime(d_str, "%Y-%m-%d")
            day_label = f"Hoje ({dt_obj.strftime('%d/%m')})" if i == 0 else f"{weekdays_pt[dt_obj.weekday()]} ({dt_obj.strftime('%d/%m')})"
        except Exception:
            day_label = d_str
        hourly = day_obj.get("hourly") or []
        if i == 0 and hourly:
            bars = [int(float(h.get("tempC", 22))) for h in hourly]
        mid_h = hourly[len(hourly)//2] if hourly else {}
        h_desc = ""
        if mid_h.get("lang_pt"):
            h_desc = mid_h["lang_pt"][0].get("value", "")
        if not h_desc and mid_h.get("weatherDesc"):
            h_desc = mid_h["weatherDesc"][0].get("value", "Parc. Nublado")
        rain_prob = max([int(float(h.get("chanceofrain", 0))) for h in hourly] or [0])
        rain_mm = round(sum([float(h.get("precipMM", 0.0)) for h in hourly]), 1)
        wind_max = max([int(float(h.get("windspeedKmph", 10))) for h in hourly] or [10])
        astro = (day_obj.get("astronomy") or [{}])[0]
        forecast_days.append({
            "day": day_label,
            "condition": h_desc or desc_pt or "Parc. Nublado",
            "min": int(float(day_obj.get("mintempC", 18))),
            "max": int(float(day_obj.get("maxtempC", 26))),
            "rain": rain_prob,
            "rain_mm": rain_mm,
            "wind": wind_max,
            "uv": float(day_obj.get("uvIndex", 0) or 0),
            "sunrise": astro.get("sunrise", "--:--"),
            "sunset": astro.get("sunset", "--:--")
        })

    if not bars:
        t_cur = int(float(cur.get("temp_C", 22)))
        bars = [t_cur] * 12

    return {
        "id": loc.get("id", "sp"),
        "city": loc.get("name", "São Paulo, SP"),
        "temp": int(float(cur.get("temp_C", 22))),
        "feels_like": int(float(cur.get("FeelsLikeC", cur.get("temp_C", 22)))),
        "humidity": int(float(cur.get("humidity", 60))),
        "wind": int(float(cur.get("windspeedKmph", 10))),
        "condition": desc_pt or "Parc. Nublado",
        "bars": bars,
        "rain_prob": forecast_days[0]["rain"] if forecast_days else 0,
        "rain_mm": forecast_days[0]["rain_mm"] if forecast_days else 0.0,
        "daily": forecast_days
    }

def fetch_single_location_weather(loc):
    lat = loc.get("lat", -23.5505)
    lon = loc.get("lon", -46.6333)
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m"
        "&hourly=temperature_2m,precipitation_probability"
        "&daily=weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,uv_index_max,precipitation_sum,precipitation_probability_max,wind_speed_10m_max"
        "&forecast_days=15&timezone=America%2FSao_Paulo"
    )
    endpoints = [
        url,
        url.replace("https://api.open-meteo.com/v1/forecast?", "https://api.open-meteo.com/v1/gfs?"),
    ]
    r = None
    last_err = None
    for ep in endpoints:
        for attempt in range(2):
            try:
                resp = requests.get(ep, timeout=8)
                resp.raise_for_status()
                payload = resp.json()
                if payload.get("error") or not payload.get("current"):
                    raise RuntimeError(payload.get("reason", "Open-Meteo sem dados"))
                r = payload
                break
            except Exception as e:
                last_err = e
                time.sleep(0.5)
        if r is not None:
            break
    if r is None:
        print(f"[WARN] Open-Meteo indisponivel para {loc.get('name')} ({last_err}), tentando met.no...")
        try:
            return _fetch_metno_fallback(loc)
        except Exception as e_met:
            print(f"[WARN] met.no falhou para {loc.get('name')} ({e_met}), usando wttr.in")
            return _fetch_wttr_fallback(loc)
    cur = r.get("current", {})
    code = cur.get("weather_code", 0)
    desc_map = {
        0: "Céu Limpo", 1: "Predom. Limpo", 2: "Parc. Nublado", 3: "Nublado",
        45: "Neblina", 51: "Garoa Leve", 53: "Garoa", 55: "Garoa Forte",
        61: "Chuva Leve", 63: "Chuva", 65: "Chuva Forte",
        80: "Pancadas Leves", 81: "Pancadas", 82: "Chuva Intensa",
        95: "Trovoadas", 96: "Tempestade"
    }
    hourly_temps = r.get("hourly", {}).get("temperature_2m", [])[:24]
    bars = hourly_temps[::2] if hourly_temps else [20] * 12

    daily = r.get("daily", {})
    dates = daily.get("time", [])
    maxs = daily.get("temperature_2m_max", [])
    mins = daily.get("temperature_2m_min", [])
    codes = daily.get("weather_code", [])
    rain_probs = daily.get("precipitation_probability_max", [])
    rain_sums = daily.get("precipitation_sum", [])
    winds = daily.get("wind_speed_10m_max", [])
    uvs = daily.get("uv_index_max", [])
    sunrises = daily.get("sunrise", [])
    sunsets = daily.get("sunset", [])
    weekdays_pt = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]

    forecast_days = []
    for i, d_str in enumerate(dates):
        try:
            dt_obj = datetime.strptime(d_str, "%Y-%m-%d")
            day_label = f"Hoje ({dt_obj.strftime('%d/%m')})" if i == 0 else f"{weekdays_pt[dt_obj.weekday()]} ({dt_obj.strftime('%d/%m')})"
        except Exception:
            day_label = d_str
        w_code = codes[i] if i < len(codes) else 0
        sr = sunrises[i].split("T")[1] if i < len(sunrises) and "T" in sunrises[i] else "--:--"
        ss = sunsets[i].split("T")[1] if i < len(sunsets) and "T" in sunsets[i] else "--:--"
        forecast_days.append({
            "day": day_label,
            "condition": desc_map.get(w_code, "Nublado"),
            "min": round(mins[i]) if i < len(mins) and mins[i] is not None else "--",
            "max": round(maxs[i]) if i < len(maxs) and maxs[i] is not None else "--",
            "rain": int(rain_probs[i]) if i < len(rain_probs) and rain_probs[i] is not None else 0,
            "rain_mm": round(float(rain_sums[i]), 1) if i < len(rain_sums) and rain_sums[i] is not None else 0.0,
            "wind": round(float(winds[i])) if i < len(winds) and winds[i] is not None else 0,
            "uv": round(float(uvs[i]), 1) if i < len(uvs) and uvs[i] is not None else 0,
            "sunrise": sr,
            "sunset": ss
        })

    today_rain = forecast_days[0]["rain"] if forecast_days else 0
    today_rain_mm = forecast_days[0]["rain_mm"] if forecast_days else 0.0

    return {
        "id": loc.get("id", "sp"),
        "city": loc.get("name", "São Paulo, SP"),
        "temp": round(cur.get("temperature_2m", 23)),
        "feels_like": round(cur.get("apparent_temperature", 24)),
        "humidity": int(cur.get("relative_humidity_2m", 60)),
        "wind": round(float(cur.get("wind_speed_10m", 10))),
        "condition": desc_map.get(code, "Nublado"),
        "bars": [round(x) for x in bars],
        "rain_prob": today_rain,
        "rain_mm": today_rain_mm,
        "daily": forecast_days
    }

def fetch_weather(cfg, locations=None):
    locs = locations or [{"id": "sp", "name": cfg.get("city", "São Paulo, SP"), "lat": cfg.get("lat", -23.5505), "lon": cfg.get("lon", -46.6333)}]
    by_id = {}
    prev_regions = {}
    try:
        cache_file = os.path.join(os.path.dirname(CONFIG_PATH), "..", "data", "cache.json")
        if os.path.exists(cache_file):
            with open(cache_file, "r", encoding="utf-8") as cf:
                prev_regions = (json.load(cf).get("weather") or {}).get("regions") or {}
    except Exception:
        prev_regions = {}

    for loc in locs:
        try:
            by_id[loc["id"]] = fetch_single_location_weather(loc)
        except Exception as e:
            print(f"[WARN] Weather {loc.get('name')}: {e}")
            if loc["id"] in prev_regions and prev_regions[loc["id"]].get("daily"):
                by_id[loc["id"]] = prev_regions[loc["id"]]
    if "sp" not in by_id:
        try:
            by_id["sp"] = fetch_single_location_weather({"id": "sp", "name": "São Paulo, SP", "lat": -23.5505, "lon": -46.6333})
        except Exception as e:
            print(f"[WARN] Weather default SP: {e}")
    default_w = by_id.get("sp") or next(iter(by_id.values()), {
        "id": "sp", "city": "São Paulo, SP", "temp": "--", "feels_like": "--",
        "humidity": "--", "wind": "--", "condition": "Offline", "bars": [20]*12, "daily": []
    })
    res = dict(default_w)
    res["regions"] = by_id
    return res

def build_spark_points(values):
    vals = [float(v) for v in values if v is not None]
    if len(vals) < 2:
        return ""
    mn, mx = min(vals), max(vals)
    span = (mx - mn) or 1e-6
    w, h = 64, 22
    pts = []
    for i, v in enumerate(vals):
        x = round((i / (len(vals) - 1)) * w, 1)
        y = round(h - 2 - ((v - mn) / span) * (h - 4), 1)
        pts.append(f"{x},{y}")
    return " ".join(pts)

def fetch_fiat_frankfurter(base, quote="BRL"):
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=12)
    url = f"https://api.frankfurter.app/{start}..{end}?from={base}&to={quote}"
    r = requests.get(url, timeout=10).json()
    rates = r.get("rates", {})
    ordered_days = sorted(rates.keys())[-7:]
    series = [rates[d][quote] for d in ordered_days if quote in rates[d]]
    price = series[-1]
    prev = series[-2] if len(series) >= 2 else price
    pct = ((price - prev) / prev * 100) if prev else 0.0
    return f"R${price:,.4f}", round(pct, 2), build_spark_points(series)

def fetch_all_crypto_coingecko(ids_list):
    joined = ",".join(ids_list)
    url = (
        "https://api.coingecko.com/api/v3/coins/markets"
        f"?vs_currency=usd&ids={joined}&sparkline=true&price_change_percentage=24h"
    )
    arr = requests.get(url, headers=HEADERS, timeout=12).json()
    out = {}
    for item in arr:
        cid = item["id"]
        price = float(item["current_price"])
        pct = float(item.get("price_change_percentage_24h") or 0.0)
        spark_raw = item.get("sparkline_in_7d", {}).get("price", [])
        step = max(1, len(spark_raw) // 16)
        series = spark_raw[::step][-16:]
        out[cid] = (f"${price:,.2f}", round(pct, 2), build_spark_points(series))
    return out

def fetch_tradingview_index(market_region, tv_ticker, prefix=""):
    url = f"https://scanner.tradingview.com/{market_region}/scan"
    payload = {
        "symbols": {"tickers": [tv_ticker], "query": {"types": []}},
        "columns": ["close", "change", "open", "high", "low"]
    }
    r = requests.post(url, json=payload, headers=HEADERS, timeout=10)
    r.raise_for_status()
    data = r.json().get("data", [])
    if not data or not data[0].get("d"):
        raise RuntimeError(f"TradingView sem dados para {tv_ticker}")
    close_val, change_pct, open_val, high_val, low_val = data[0]["d"]
    price = float(close_val)
    pct = float(change_pct or 0.0)
    prev = price / (1 + pct / 100) if (1 + pct / 100) != 0 else float(open_val or price)
    series = [prev, float(open_val or prev), float(low_val or price), float(high_val or price), price]
    return f"{prefix}{price:,.2f}", round(pct, 2), build_spark_points(series)

def fetch_index_reliable(sym, prefix=""):
    if sym == "^BVSP":
        return fetch_tradingview_index("brazil", "BMFBOVESPA:IBOV", prefix="")
    if sym == "^GSPC":
        return fetch_tradingview_index("america", "SP:SPX", prefix="$")
    raise RuntimeError("Indice nao mapeado")

def fetch_markets(symbols):
    cg_map = {"BTC-USD": "bitcoin", "ETH-USD": "ethereum", "SOL-USD": "solana"}
    cg_cache = {}
    try:
        cg_cache = fetch_all_crypto_coingecko(list(cg_map.values()))
    except Exception as e:
        print(f"[WARN] CoinGecko batch: {e}")

    results = []
    for m in symbols:
        sym = m["symbol"]
        try:
            if sym == "USDBRL=X":
                price, pct, pts = fetch_fiat_frankfurter("USD", "BRL")
            elif sym == "EURBRL=X":
                price, pct, pts = fetch_fiat_frankfurter("EUR", "BRL")
            elif sym in cg_map:
                price, pct, pts = cg_cache[cg_map[sym]]
            else:
                prefix = "$" if sym == "^GSPC" else ""
                price, pct, pts = fetch_index_reliable(sym, prefix=prefix)

            results.append({
                "symbol": sym,
                "label": m["label"],
                "price": price,
                "pct": pct,
                "points": pts
            })
        except Exception as e:
            print(f"[WARN] Market {sym}: {e}")
            results.append({"symbol": sym, "label": m["label"], "price": "--", "pct": 0.0, "points": ""})
    return results

def get_daily_english_tip():
    tips = [
        {
            "term": "Pinpoint the root cause",
            "category": "incidents",
            "type": "Verb Phrase · Incidentes & NOC",
            "meaning": "Identificar com precisão a causa raiz de um incidente ou falha.",
            "trap": "Evite traduzir literalmente 'pinpoint' como 'alfinetar'; em contexto técnico significa 'localizar/precisar com exatidão'.",
            "example": "We isolated the BGP flap and pinpointed the root cause to a faulty optic on the core switch."
        },
        {
            "term": "Rule out",
            "category": "incidents",
            "type": "Phrasal Verb · Incidentes & NOC",
            "meaning": "Descartar uma hipótese ou possibilidade durante uma investigação.",
            "trap": "Muito usado em bridge/call técnica quando você elimina uma camada ou causa suspeita.",
            "example": "Packet captures helped us rule out packet loss on the Dedicated Interconnect link."
        },
        {
            "term": "Narrow down",
            "category": "incidents",
            "type": "Phrasal Verb · Incidentes & NOC",
            "meaning": "Restringir ou afunilar as possíveis causas de um problema.",
            "trap": "Diferente de 'rule out' (descartar), 'narrow down' é afunilar até chegar no culpado.",
            "example": "Checking the flow logs narrowed the issue down to an asymmetric routing path."
        },
        {
            "term": "Mitigate vs. Remediate",
            "category": "incidents",
            "type": "Security & Blue Team · Incidentes & NOC",
            "meaning": "Mitigar é conter o impacto imediato; remediar é corrigir a falha na raiz.",
            "trap": "Em post-mortem e incident response, mostrar que você mitigou rápido e depois remediou conta muito.",
            "example": "Cloud Armor mitigated the DDoS spike immediately while we remediated the exposed endpoint."
        },
        {
            "term": "Blast radius",
            "category": "cloud",
            "type": "Noun · Cloud & NetOps",
            "meaning": "Raio de impacto; o quanto de uma arquitetura é afetado se algo falhar.",
            "trap": "É uma das expressões mais comuns em design review de rede, VPC, firewall e cloud.",
            "example": "Segmenting the VPCs reduces the blast radius if a firewall rule misconfiguration happens."
        },
        {
            "term": "Single point of failure (SPOF)",
            "category": "cloud",
            "type": "Architecture Term · Cloud & NetOps",
            "meaning": "Ponto único de falha cuja queda derruba todo o serviço ou rota.",
            "trap": "Costuma aparecer junto de 'active-passive', 'redundant' ou 'high availability'.",
            "example": "Deploying active-passive FortiGate pairs eliminates any single point of failure at the perimeter."
        },
        {
            "term": "Bottleneck",
            "category": "cloud",
            "type": "Noun · Cloud & NetOps",
            "meaning": "Gargalo que limita a vazão, latência ou performance do sistema.",
            "trap": "Pronuncia-se algo como 'bótl-nek' (gargalo de garrafa).",
            "example": "The legacy firewall became a throughput bottleneck after migrating workloads to Google Cloud."
        },
        {
            "term": "Roll out / Roll back",
            "category": "cloud",
            "type": "Phrasal Verbs · Cloud & NetOps",
            "meaning": "Roll out é implantar/subir gradualmente; roll back é reverter a mudança.",
            "trap": "Essencial em janelas de mudança (change window), automação e pipelines.",
            "example": "We tested the Ansible playbook in staging before rolling it out across production switches."
        },
        {
            "term": "Under the hood",
            "category": "cloud",
            "type": "Idiom · Cloud & NetOps",
            "meaning": "Por baixo dos panos; como uma tecnologia ou protocolo funciona internamente.",
            "trap": "Ótimo para explicar o que acontece no control plane/data plane além da interface.",
            "example": "Under the hood, EVPN-VXLAN uses BGP as the control plane to distribute MAC/IP reachability."
        },
        {
            "term": "Walk someone through",
            "category": "interviews",
            "type": "Phrasal Verb · Entrevistas & Reuniões",
            "meaning": "Explicar algo passo a passo de forma clara e guiada.",
            "trap": "Excelente em entrevista técnica quando pedem para você explicar sua arquitetura ou um case.",
            "example": "Let me walk you through how we automated TACACS+ remediation across 400+ switches."
        },
        {
            "term": "Trade-off",
            "category": "interviews",
            "type": "Noun · Entrevistas & Reuniões",
            "meaning": "Relação de custo-benefício ou concessão técnica entre duas decisões.",
            "trap": "Em nível sênior/especialista, sempre explique os trade-offs da sua escolha.",
            "example": "There is a trade-off between strict WAF inspection latency and throughput at peak traffic."
        },
        {
            "term": "Bring up / Spin up",
            "category": "interviews",
            "type": "Phrasal Verbs · Entrevistas & Reuniões",
            "meaning": "Bring up é subir/ativar um link, interface ou serviço; spin up é provisionar rápido (VM, lab, ambiente).",
            "trap": "Muito natural no dia a dia de redes, labs e cloud.",
            "example": "I spun up a lab topology to reproduce the routing behavior before changing production."
        }
    ]
    day_idx = datetime.now().timetuple().tm_yday % len(tips)
    return {"today": tips[day_idx], "all": tips}

def collect_all():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    now_sp = datetime.now(timezone(timedelta(hours=-3)))
    data = {
        "updated_at": now_sp.strftime("%d/%m/%Y %H:%M:%S"),
        "english_tip": get_daily_english_tip(),
        "weather": fetch_weather(cfg.get("weather", {}), cfg.get("weather_locations")),
        "inicio": {
            "quick_nav": cfg["inicio"]["quick_nav"],
            "services": run_checks(cfg["inicio"]["services"]),
            "latency_checks": run_checks(cfg["inicio"]["latency_checks"]),
            "giro_rapido": fetch_feeds(cfg["inicio"]["giro_rapido"], max_age_hours=48, limit_per_feed=10)
        },
        "noc": {
            "incidents": fetch_feeds(cfg["noc"]["incident_feeds"], max_age_hours=24, strict_time=True, skip_maintenance=True, limit_per_feed=6),
            "security": fetch_feeds(cfg["noc"]["security_feeds"], max_age_hours=72, limit_per_feed=5),
            "provider_checks": run_checks(cfg["noc"]["provider_checks"]),
            "diag_links": cfg["noc"]["diag_links"]
        },
        "tech": {
            "comunidade": fetch_feeds(cfg["tech"]["comunidade"], max_age_hours=72, limit_per_feed=10),
            "brasil": fetch_feeds(cfg["tech"]["brasil"], max_age_hours=72, limit_per_feed=6),
            "ia_cloud": fetch_feeds(cfg["tech"]["ia_cloud"], max_age_hours=72, limit_per_feed=6),
            "hacker_news": fetch_feeds(cfg["tech"]["hacker_news"], max_age_hours=72, limit_per_feed=12)
        },
        "mundo": {
            "politica_br": fetch_feeds(cfg["mundo"]["politica_br"], max_age_hours=72, limit_per_feed=6),
            "internacional": fetch_feeds(cfg["mundo"]["internacional"], max_age_hours=72, limit_per_feed=5),
            "defesa_geo": fetch_feeds(cfg["mundo"]["defesa_geo"], max_age_hours=72, limit_per_feed=6),
            "fontes_estrategicas": cfg["mundo"]["fontes_estrategicas"]
        },
        "financas": {
            "markets": fetch_markets(cfg["financas"]["markets"]),
            "economia_br": fetch_feeds(cfg["financas"]["economia_br"], max_age_hours=96, limit_per_feed=5),
            "cripto": fetch_feeds(cfg["financas"]["cripto"], max_age_hours=96, limit_per_feed=6),
            "globais": fetch_feeds(cfg["financas"]["globais"], max_age_hours=120, limit_per_feed=10)
        },
        "jobs": {
            "oportunidades_br": fetch_feeds(cfg["jobs"]["oportunidades_br"], max_age_hours=360, limit_per_feed=20),
            "remoto_intl": fetch_feeds(cfg["jobs"]["remoto_intl"], max_age_hours=360, limit_per_feed=25),
            "buscas_diretas": cfg["jobs"]["buscas_diretas"],
            "portais_complementares": cfg["jobs"]["portais_complementares"]
        }
    }

    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    tmp_path = CACHE_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, CACHE_PATH)
    print(f"[OK] Cache SysBrief atualizado em {data['updated_at']}")

if __name__ == "__main__":
    collect_all()
