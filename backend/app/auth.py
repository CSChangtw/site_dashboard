import hashlib
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from .db import get_db
from .models import User

log = logging.getLogger("auth")

SECRET_KEY = os.getenv("SECRET_KEY") or ""
if not SECRET_KEY:
    SECRET_KEY = secrets.token_urlsafe(32)
    log.warning("未設定 SECRET_KEY，已產生暫時金鑰；重啟後所有人需重新登入。")
EDGE_API_KEY = os.getenv("EDGE_API_KEY", "")
TOKEN_HOURS = int(os.getenv("TOKEN_HOURS", "12"))
ROLES = ("admin", "manager", "viewer")
RANK = {"viewer": 0, "manager": 1, "admin": 2}


def hash_pw(pw: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 240_000)
    return f"pbkdf2${salt}${dk.hex()}"


def check_pw(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 240_000)
    return hmac.compare_digest(dk.hex(), h)


def make_token(user: User) -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS)
    return jwt.encode({"sub": str(user.id), "role": user.role, "exp": exp}, SECRET_KEY, algorithm="HS256")


def user_from_token(token: str, db: Session) -> User:
    try:
        data = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "登入已失效，請重新登入")
    user = db.get(User, int(data["sub"]))
    if not user or not user.active:
        raise HTTPException(401, "帳號不存在或已停用")
    return user


def current_user(
    authorization: str = Header(default=""),
    token: str = Query(default=""),  # <img> 與 WebSocket 無法帶標頭，改用查詢參數
    db: Session = Depends(get_db),
) -> User:
    raw = authorization.removeprefix("Bearer ").strip() or token
    if not raw:
        raise HTTPException(401, "請先登入")
    return user_from_token(raw, db)


def require(role: str):
    def dep(user: User = Depends(current_user)) -> User:
        if RANK[user.role] < RANK[role]:
            raise HTTPException(403, "權限不足")
        return user
    return dep


def edge_key(x_edge_key: str = Header(default="")):
    if not EDGE_API_KEY:
        raise HTTPException(503, "伺服器未設定 EDGE_API_KEY，無法接收邊緣主機資料")
    if not hmac.compare_digest(x_edge_key, EDGE_API_KEY):
        raise HTTPException(401, "邊緣主機金鑰錯誤")
