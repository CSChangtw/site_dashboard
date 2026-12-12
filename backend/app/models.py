from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def now() -> datetime:
    return datetime.now().replace(microsecond=0)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(64), default="")
    pw_hash: Mapped[str] = mapped_column(String(256))
    # admin：系統設定；manager：處置風險；viewer：唯讀（業主、監造）
    role: Mapped[str] = mapped_column(String(16), default="viewer")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Site(Base):
    __tablename__ = "site"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), default="工地")
    address: Mapped[str] = mapped_column(String(256), default="")
    start_month: Mapped[str] = mapped_column(String(7), default="2025-10")  # YYYY-MM
    months: Mapped[int] = mapped_column(Integer, default=24)
    last_incident: Mapped[date | None] = mapped_column(Date, nullable=True)
    wind_limit: Mapped[float] = mapped_column(Float, default=10.0)  # 塔吊停機風速 m/s
    max_cameras: Mapped[int] = mapped_column(Integer, default=16)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)  # 工地座標（天氣資料用）
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)


class Camera(Base):
    __tablename__ = "cameras"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    rtsp_url: Mapped[str] = mapped_column(String(512), default="")
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    # 禁區：[{"name": "5F 開口", "box": [x, y, w, h]（0–1 正規化）, "level": "h"}]
    zones: Mapped[list] = mapped_column(JSON, default=list)
    live_url: Mapped[str] = mapped_column(String(512), default="")  # 即時影片用子碼流（空白則用主碼流）
    live_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # 有人觀看時延長


class Detection(Base):
    """邊緣主機每次推論的結果。只保留最近 24 小時。"""
    __tablename__ = "detections"
    id: Mapped[int] = mapped_column(primary_key=True)
    camera_id: Mapped[int] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    objects: Mapped[list] = mapped_column(JSON, default=list)
    activity: Mapped[str] = mapped_column(String(64), default="")
    activity_conf: Mapped[float] = mapped_column(Float, default=0)
    persons: Mapped[int] = mapped_column(Integer, default=0)
    no_helmet: Mapped[int] = mapped_column(Integer, default=0)


class Risk(Base):
    __tablename__ = "risks"
    id: Mapped[int] = mapped_column(primary_key=True)
    camera_id: Mapped[int | None] = mapped_column(ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    level: Mapped[str] = mapped_column(String(1))  # h / m / l
    title: Mapped[str] = mapped_column(String(128))
    detail: Mapped[str] = mapped_column(Text, default="")
    fix: Mapped[str] = mapped_column(Text, default="")
    owner: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open / resolved
    hits: Mapped[int] = mapped_column(Integer, default=1)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolved_by: Mapped[str] = mapped_column(String(64), default="")


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    level: Mapped[str] = mapped_column(String(8), default="info")  # bad / warn / ok / info
    message: Mapped[str] = mapped_column(Text)


class MetricSnapshot(Base):
    """門禁、IoT、機具、材料等非影像數據，每次上傳一筆。"""
    __tablename__ = "metrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class ProgressPoint(Base):
    __tablename__ = "progress"
    id: Mapped[int] = mapped_column(primary_key=True)
    month: Mapped[str] = mapped_column(String(7), unique=True)  # YYYY-MM（月底累計）
    plan: Mapped[float] = mapped_column(Float)
    actual: Mapped[float | None] = mapped_column(Float, nullable=True)


class Setting(Base):
    """管理者在設定介面修改的參數（AI、推播、即時影片…），覆蓋環境變數預設值。"""
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


class PushSub(Base):
    """手機 / 電腦瀏覽器的 Web Push 訂閱。"""
    __tablename__ = "push_subs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(1024), unique=True)
    keys: Mapped[dict] = mapped_column(JSON, default=dict)
    levels: Mapped[str] = mapped_column(String(8), default="h,m")
    device: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class LineTarget(Base):
    """LINE 官方帳號被加入的群組或加好友的使用者，由 Webhook 自動收集。"""
    __tablename__ = "line_targets"
    id: Mapped[int] = mapped_column(primary_key=True)
    target_id: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(8))  # group / room / user
    name: Mapped[str] = mapped_column(String(128), default="")
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=now)


class WorkItem(Base):
    """進度概估的工項（WBS）。"""
    __tablename__ = "work_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    weight: Mapped[float] = mapped_column(Float, default=1)  # 權重（如工程款比例 %）
    unit: Mapped[str] = mapped_column(String(16), default="式")
    plan_qty: Mapped[float] = mapped_column(Float, default=1)
    done_qty: Mapped[float] = mapped_column(Float, default=0)  # 人工回報的完成量（或自動來源的起算基準）
    start_month: Mapped[str] = mapped_column(String(7))
    end_month: Mapped[str] = mapped_column(String(7))
    # manual：人工回報；concrete：累計混凝土澆置量；ai：AI 判識作業人時 × 生產力
    source: Mapped[str] = mapped_column(String(16), default="manual")
    activity: Mapped[str] = mapped_column(String(64), default="")  # source=ai 時對應的工序名稱
    rate: Mapped[float] = mapped_column(Float, default=0)  # 每人時完成量
    sort: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class DailyStat(Base):
    """每日彙總：AI 各工序作業人秒（act:工序）、當日混凝土澆置量（concrete）。"""
    __tablename__ = "daily_stats"
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    key: Mapped[str] = mapped_column(String(80), index=True)
    value: Mapped[float] = mapped_column(Float, default=0)
