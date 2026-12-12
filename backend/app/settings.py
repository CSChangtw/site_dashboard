"""管理者設定。預設值來自環境變數，管理者在設定介面修改後存入資料庫並優先使用。"""
import copy
import os

from sqlalchemy.orm import Session

from .models import Setting


def _env_list(k: str) -> list[str]:
    return [x for x in os.getenv(k, "").split(",") if x]


DEFAULTS: dict[str, dict] = {
    "general": {
        "public_url": os.getenv("PUBLIC_URL", ""),  # 對外網址，例如 https://dashboard.example.com
        "contact_email": os.getenv("CONTACT_EMAIL", ""),  # Web Push 規範要求的聯絡信箱
    },
    "ai": {
        "conf": float(os.getenv("AI_CONF", "0.4")),  # 信心門檻
        "interval": float(os.getenv("AI_INTERVAL", "2")),  # 每支鏡頭推論間隔（秒）
        "blur_faces": True,
        "max_width": 1280,
        "class_map": {},  # 模型類別名稱 → 系統類別
        "model_name": "", "model_sha": "", "model_size": 0, "model_uploaded_at": "",
    },
    "weather": {
        "enabled": os.getenv("WEATHER_ENABLED", "1") != "0",  # Open-Meteo 天氣資料
        "interval_min": int(os.getenv("WEATHER_INTERVAL_MIN", "15")),  # 更新間隔（分鐘）；Open-Meteo 觀測約 15 分鐘更新一次
        "alerts": True,  # 依預報開強風、豪雨風險
        "rain_alert_mm": 10.0,  # 時雨量警戒值 mm/h
        "api_key": os.getenv("OPEN_METEO_API_KEY", ""),  # 商業方案金鑰；空白＝免費版（限非商業使用）
    },
    "notify": {
        "levels": _env_list("NOTIFY_LEVELS") or ["h"],
        "push_enabled": True,
        "line_enabled": bool(os.getenv("LINE_CHANNEL_TOKEN")),
        "line_token": os.getenv("LINE_CHANNEL_TOKEN", ""),
        "line_secret": os.getenv("LINE_CHANNEL_SECRET", ""),
        "webhook_enabled": bool(os.getenv("NOTIFY_WEBHOOK_URL")),
        "webhook_url": os.getenv("NOTIFY_WEBHOOK_URL", ""),
    },
    "live": {
        "enabled": os.getenv("LIVE_ENABLED", "0") == "1",
        # 邊緣主機推流目的地（MediaMTX 的 RTSP 位址）
        "publish_url": os.getenv("LIVE_PUBLISH_URL", ""),
        # 瀏覽器播放位址前綴（經反向代理）
        "play_base": os.getenv("LIVE_PLAY_BASE", "/live"),
        "encoder": "copy",  # copy：不轉碼；libx264：CPU 轉碼；h264_nvenc：NVIDIA 顯示卡轉碼
        "bitrate": 1500,  # 轉碼時的位元率 kbps
        "max_streams": 4,  # 同時即時觀看路數上限（控制工地上傳頻寬）
    },
}
SECRETS = {"notify": ("line_token", "line_secret"), "weather": ("api_key",)}
TYPES = {"general": {}, "ai": {"conf": float, "interval": float, "max_width": int},
         "notify": {}, "live": {"bitrate": int, "max_streams": int},
         "weather": {"interval_min": int, "rain_alert_mm": float}}
READONLY = {"ai": ("model_name", "model_sha", "model_size", "model_uploaded_at")}
LIMITS = {("ai", "conf"): (0.05, 0.95), ("ai", "interval"): (0.5, 60), ("ai", "max_width"): (320, 3840),
          ("live", "bitrate"): (200, 8000), ("live", "max_streams"): (1, 64),
          ("weather", "interval_min"): (5, 120), ("weather", "rain_alert_mm"): (1, 200)}


def get(db: Session, section: str) -> dict:
    data = copy.deepcopy(DEFAULTS.get(section, {}))
    row = db.get(Setting, section)
    if row and isinstance(row.value, dict):
        data.update(row.value)
    return data


def put(db: Session, section: str, patch: dict, internal: bool = False) -> dict:
    """internal=True 允許寫入唯讀欄位（如模型資訊）與不在預設表內的區段（如 VAPID 金鑰）。"""
    if section not in DEFAULTS and not internal:
        raise ValueError("未知的設定區段")
    cur = get(db, section)
    for k, v in patch.items():
        if not internal:
            if k not in DEFAULTS[section] or k in READONLY.get(section, ()):
                raise ValueError(f"不可修改的欄位：{k}")
            if k in SECRETS.get(section, ()) and v is None:
                continue  # 前端沒改密碼欄位
            t = TYPES.get(section, {}).get(k)
            if t:
                v = t(v)
                lo, hi = LIMITS.get((section, k), (None, None))
                if lo is not None and not lo <= v <= hi:
                    raise ValueError(f"{k} 需介於 {lo} 與 {hi}")
            elif isinstance(DEFAULTS[section][k], bool):
                v = bool(v)
            if section == "notify" and k == "levels":
                v = [x for x in v if x in ("h", "m", "l")]
            if section == "live" and k == "encoder" and v not in ("copy", "libx264", "h264_nvenc"):
                raise ValueError("encoder 需為 copy、libx264 或 h264_nvenc")
            if section == "ai" and k == "class_map":
                if not isinstance(v, dict):
                    raise ValueError("class_map 需為物件")
                v = {str(a)[:64]: str(b)[:32] for a, b in v.items()}
        cur[k] = v
    row = db.get(Setting, section)
    if row:
        row.value = dict(cur)
    else:
        db.add(Setting(key=section, value=dict(cur)))
    return cur


def public(section: str, data: dict) -> dict:
    """回傳給前端：密碼類欄位只告知是否已設定。"""
    out = dict(data)
    for k in SECRETS.get(section, ()):
        out[k + "_set"] = bool(out.pop(k, ""))
    return out
