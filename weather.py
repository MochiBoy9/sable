"""Weather from Open-Meteo, which needs no account. It only ever sees the coordinates of the chosen place."""
import json
import time
import urllib.parse
import urllib.request

EVERY = 20 * 60
SKY = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Freezing fog", 51: "Light drizzle", 53: "Drizzle",
       55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain",
       66: "Freezing rain", 67: "Freezing rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Light showers",
       81: "Showers", 82: "Heavy showers", 85: "Snow showers", 86: "Heavy snow showers", 95: "Thunderstorm", 96: "Thunderstorm, hail",
       97: "Heavy thunderstorm", 99: "Thunderstorm, heavy hail"}


def _get(host, path, **query):
    req = urllib.request.Request(f"https://{host}{path}?{urllib.parse.urlencode(query)}", headers={"User-Agent": "sable"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def places(text):
    try:
        found = _get("geocoding-api.open-meteo.com", "/v1/search", name=str(text)[:80], count=6, format="json").get("results") or []
    except (OSError, ValueError) as e:
        raise ValueError("The place search could not be reached. Check your internet connection.") from e
    return [{"name": p["name"], "area": ", ".join(x for x in (p.get("admin1"), p.get("country")) if x and x != p["name"]),
             "lat": round(p["latitude"], 3), "lon": round(p["longitude"], 3)} for p in found]


def forecast(place):
    """Everything in Celsius and km/h. The window converts, so changing the unit needs no new download."""
    d = _get("api.open-meteo.com", "/v1/forecast", latitude=place["lat"], longitude=place["lon"], timezone="auto", timeformat="unixtime",
             forecast_days=7, current="temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,is_day,wind_speed_10m",
             hourly="temperature_2m,weather_code,precipitation_probability,is_day",
             daily="weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,uv_index_max,precipitation_probability_max")
    return shape(d, place)


def shape(d, place, now=None):
    now, c, h, day = now or time.time(), d["current"], d["hourly"], d["daily"]
    hours = [{"at": t, "temp": h["temperature_2m"][i], "code": h["weather_code"][i], "rain": h["precipitation_probability"][i] or 0,
              "day": bool(h["is_day"][i])} for i, t in enumerate(h["time"]) if t > now - 3600 and h["temperature_2m"][i] is not None][:25]
    return {"place": place["name"], "at": now, "offset": d.get("utc_offset_seconds", 0), "temp": c["temperature_2m"],
            "feels": c["apparent_temperature"], "humidity": c["relative_humidity_2m"], "wind": c["wind_speed_10m"],
            "code": c["weather_code"], "sky": SKY.get(c["weather_code"], ""), "day": bool(c["is_day"]), "hours": hours,
            "days": [{"at": t, "code": day["weather_code"][i], "max": day["temperature_2m_max"][i], "min": day["temperature_2m_min"][i],
                      "sunrise": day["sunrise"][i], "sunset": day["sunset"][i], "uv": day["uv_index_max"][i],
                      "rain": day["precipitation_probability_max"][i] or 0} for i, t in enumerate(day["time"])],
            "soon": soon(hours)}


def soon(hours):
    """The next change worth knowing: {'what': 'Rain', 'at': time}, or None."""
    wet = lambda x: x["code"] >= 51 and x["rain"] >= 40
    name = lambda x: "Storms" if x["code"] >= 95 else "Snow" if x["code"] in (71, 73, 75, 77, 85, 86) else "Rain"
    if not hours:
        return None
    if wet(hours[0]):
        dry = next((x for x in hours[1:13] if not wet(x)), None)
        return {"what": f"{name(hours[0])} stops", "at": dry["at"]} if dry else None
    first = next((x for x in hours[1:13] if wet(x)), None)
    return {"what": name(first), "at": first["at"]} if first else None
