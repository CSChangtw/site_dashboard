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
