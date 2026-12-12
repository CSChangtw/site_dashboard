"""Open-Meteo 天氣：解析、預報風險、自動結案、設定與座標驗證（以假資料模擬，不連外）。"""
from datetime import datetime, timedelta, timezone

import pytest


def sample(gust_now=5.0, gust_later=6.0, rain_later=0.0, offset=8 * 3600):
    t0 = (datetime.now(timezone.utc) + timedelta(seconds=offset)).replace(minute=0, second=0, microsecond=0)
    hrs = [(t0 + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in range(24)]
    g = [gust_now] + [gust_later] * 23
    r = [0.0, rain_later] + [0.0] * 22
    return {
        "latitude": 25.0, "longitude": 121.5, "elevation": 10, "utc_offset_seconds": offset,
        "current": {"time": hrs[0][:11] + "15", "temperature_2m": 22.7, "apparent_temperature": 23.4, "relative_humidity_2m": 84,
                    "precipitation": 0.1, "weather_code": 61, "wind_speed_10m": 4.0, "wind_gusts_10m": gust_now, "wind_direction_10m": 82},
        "hourly": {"time": hrs, "temperature_2m": [22] * 24, "precipitation_probability": [60] * 24, "precipitation": r,
                   "weather_code": [61] * 24, "wind_gusts_10m": g},
    }


def test_parse_and_desc():
    from app import weather
    d = weather.parse(sample())
    assert d["current"]["desc"] == "小雨" and len(d["hourly"]) == 24 and d["utc_offset"] == 28800
    assert weather.desc(95) == "雷雨" and weather.desc(None) == "—"


def test_this_hour_uses_site_timezone():
    """伺服器在 UTC 時，仍以工地時區判斷「現在」；其他時區的工地也正確。"""
    from app import weather
    for off in (8 * 3600, -5 * 3600, 0):
        d = weather.parse(sample(offset=off))
        assert weather.this_hour(d) == d["hourly"][0]["time"]


def test_evaluate_forecast():
    from app import weather
    assert weather.evaluate(weather.parse(sample()), 10, 10) == []
    fs = weather.evaluate(weather.parse(sample(gust_later=14.2, rain_later=25)), 10, 10)
    kinds = {f.kind: f for f in fs}
    assert set(kinds) == {"wind_forecast", "rain_forecast"}
    assert "14.2" in kinds["wind_forecast"].detail and "25.0" in kinds["rain_forecast"].detail


@pytest.fixture()
def meteo(client, admin, monkeypatch):
    """啟用天氣並把 Open-Meteo 換成可控制的假資料。"""
    from app import weather
    state = {"data": sample()}

    async def fake_fetch(lat, lon, key=""):
        if state["data"] is None:
            raise RuntimeError("Open-Meteo 回應 429 Daily API request limit exceeded")
        return weather.parse(state["data"])
    monkeypatch.setattr(weather, "fetch", fake_fetch)
    assert client.put("/api/settings/weather", headers=admin, json={"enabled": True}).status_code == 200
    yield state
    client.put("/api/settings/weather", headers=admin, json={"enabled": False})


def test_refresh_dashboard_and_auto_resolve(client, admin, meteo):
    def open_kinds():
        return {r["kind"] for r in client.get("/api/risks", headers=admin).json() if r["status"] == "open"}
    meteo["data"] = sample(gust_later=15, rain_later=30)
    r = client.post("/api/weather/refresh", headers=admin)
    assert r.status_code == 200 and r.json()["current"]["desc"] == "小雨" and len(r.json()["hourly"]) == 12
    assert {"wind_forecast", "rain_forecast"} <= open_kinds()
    d = client.get("/api/dashboard", headers=admin).json()
    assert d["meteo"]["source"] == "Open-Meteo" and not d["meteo"]["stale"] and d["site"]["located"]
    # 預報解除 → 自動結案
    meteo["data"] = sample()
    client.post("/api/weather/refresh", headers=admin)
    assert not {"wind_forecast", "rain_forecast"} & open_kinds()
    # 日誌帶入 Open-Meteo 觀測
    assert "Open-Meteo" in client.get("/api/reports/daily", headers=admin).json()["text"]


def test_refresh_error_keeps_last_data(client, admin, meteo):
    client.post("/api/weather/refresh", headers=admin)
    meteo["data"] = None
    r = client.post("/api/weather/refresh", headers=admin)
    assert r.status_code == 400 and "429" in r.json()["detail"]
    m = client.get("/api/dashboard", headers=admin).json()["meteo"]
    assert m["current"]["temp"] == 22.7 and "429" in m["error"]


def test_site_coords_validation(client, admin):
    assert client.put("/api/site", headers=admin, json={"lat": 25.0}).status_code == 400
    assert client.put("/api/site", headers=admin, json={"lat": 95, "lon": 121}).status_code == 422
    assert client.put("/api/site", headers=admin, json={"lat": 25.0143, "lon": 121.4672}).status_code == 200
    s = client.get("/api/site", headers=admin).json()
    assert (s["lat"], s["lon"]) == (25.0143, 121.4672)


def test_weather_settings_secret_and_limits(client, admin):
    r = client.put("/api/settings/weather", headers=admin, json={"api_key": "k-123", "interval_min": 10})
    assert r.status_code == 200 and r.json()["api_key_set"] and "api_key" not in r.json()
    assert client.put("/api/settings/weather", headers=admin, json={"interval_min": 1}).status_code == 400
    assert client.get("/api/settings", headers=admin).json()["weather"]["api_key_set"]
    client.put("/api/settings/weather", headers=admin, json={"api_key": ""})
    assert not client.get("/api/settings", headers=admin).json()["weather"]["api_key_set"]


def test_geocode_variants():
    from app.weather import _variants
    v = _variants("臺北市大安區")
    assert v[:3] == ["台北市大安區", "大安區", "台北市大安"] and "大安" in v and "臺北市大安區" in v
    assert _variants("板橋") == ["板橋"]
