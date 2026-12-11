import hashlib
import os
import secrets
from datetime import timedelta
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.db import accounts, engine, sessions, sources
from app.domain import now

router = APIRouter()
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_hex(24))
COOKIE = "activation_session"
TTL = timedelta(hours=8)
account_fields = [col for col in accounts.columns if col.name != "password_hash"]


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def browser_write(request: Request, x_activation_request: str | None = Header(
    default=None, description="Значение 1 для запросов, изменяющих данные оператора.",
)):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and x_activation_request != "1":
        raise HTTPException(403, "Операция требует заголовок X-Activation-Request")


def operator(request: Request, _=Depends(browser_write)):
    raw = request.cookies.get(COOKIE, "")
    with engine.connect() as conn:
        row = conn.execute(select(*account_fields).join(
            sessions, sessions.c.account_id == accounts.c.id,
        ).where(sessions.c.token_hash == digest(raw), sessions.c.expires_at > now(), accounts.c.is_active)).mappings().first()
    if not row:
        raise HTTPException(401, "Войдите в систему")
    return dict(row)


def admin(account=Depends(operator)):
    if account["role"] != "ADMIN":
        raise HTTPException(403, "Требуется роль администратора")
    return account


class Credentials(BaseModel):
    login: str = Field(pattern=r"^[a-zA-Z0-9._-]{1,80}$")
    password: str = Field(min_length=1, max_length=128)


class NewAccount(Credentials):
    password: str = Field(min_length=12, max_length=128)
    role: Literal["ADMIN", "ANALYST"] = "ANALYST"


@router.post("/auth/login", dependencies=[Depends(browser_write)])
def login(body: Credentials, response: Response, request: Request):
    attempt = now()
    with engine.begin() as conn:
        row = conn.execute(select(accounts).where(accounts.c.login == body.login)).mappings().first()
        try:
            hasher.verify(row["password_hash"] if row else dummy, body.password)
        except VerificationError:
            raise HTTPException(401, "Неверный логин или пароль") from None
        if not row or not row["is_active"]:
            raise HTTPException(401, "Неверный логин или пароль")
        token = secrets.token_urlsafe(32)
        conn.execute(delete(sessions).where(
            (sessions.c.token_hash == digest(request.cookies.get(COOKIE, ""))) | (sessions.c.expires_at <= attempt),
        ))
        conn.execute(insert(sessions).values(token_hash=digest(token), account_id=row["id"], expires_at=attempt + TTL))
    response.set_cookie(COOKIE, token, max_age=int(TTL.total_seconds()), httponly=True,
                        samesite="strict", secure=os.getenv("COOKIE_SECURE") == "1")
    return {column.name: row[column.name] for column in account_fields}


@router.post("/auth/logout", dependencies=[Depends(browser_write)])
def logout(request: Request, response: Response):
    with engine.begin() as conn:
        conn.execute(delete(sessions).where(sessions.c.token_hash == digest(request.cookies.get(COOKIE, ""))))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/auth/me")
def me(account=Depends(operator)):
    return account


@router.get("/admin/accounts")
def list_accounts(_=Depends(admin)):
    with engine.connect() as conn:
        return list(conn.execute(select(*account_fields).order_by(accounts.c.id)).mappings().all())


@router.post("/admin/accounts", status_code=201)
def create_account(body: NewAccount, _=Depends(admin)):
    try:
        with engine.begin() as conn:
            return dict(conn.execute(insert(accounts).values(
                login=body.login, password_hash=hasher.hash(body.password), role=body.role,
            ).returning(*account_fields)).mappings().one())
    except IntegrityError:
        raise HTTPException(409, "Логин уже занят") from None


@router.post("/admin/accounts/{account_id}/deactivate")
def deactivate(account_id: int, _=Depends(admin)):
    with engine.begin() as conn:
        active_admins = conn.scalars(select(accounts.c.id).where(
            accounts.c.role == "ADMIN", accounts.c.is_active,
        ).order_by(accounts.c.id).with_for_update()).all()
        if active_admins == [account_id]:
            raise HTTPException(409, "Нельзя отключить последнего активного администратора")
        if not conn.execute(update(accounts).where(accounts.c.id == account_id).values(is_active=False)).rowcount:
            raise HTTPException(404, "Учётная запись не найдена")
        conn.execute(delete(sessions).where(sessions.c.account_id == account_id))
    return {"ok": True}


@router.get("/admin/sources")
def list_sources(_=Depends(admin)):
    with engine.connect() as conn:
        return list(conn.execute(select(*(col for col in sources.columns if col.name != "key_hash"))).mappings().all())
