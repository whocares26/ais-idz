"""Interactive, local SaaS simulator with server-side delivery to Activation AI."""
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from typing import Annotated, Literal

import httpx
from fastapi import Cookie, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from app.demo_clock import clock_shift
from simulator.catalog import REGIONS, SECTORS, matching_tenders

app = FastAPI(title="Тендерный подбор · учебный сервис")
web = Path(__file__).with_name("web")
app.mount("/assets", StaticFiles(directory=web), name="assets")
lock = Lock()
COMPANIES = ["Учебная компания «Вектор-01»", "Учебная компания «Маяк-02»", "Учебная компания «Кварц-03»"]
COOKIE = "tender_demo_session"


@dataclass
class Client:
    external_id: str
    company: str
    stage: str = "new"
    profile: dict | None = None
    collection: list[dict] = field(default_factory=list)
    pending: dict = field(default_factory=dict)


clients: dict[str, Client] = {}
Session = Annotated[str | None, Cookie(alias=COOKIE)]


class Registration(BaseModel):
    company: int = Field(ge=0, lt=len(COMPANIES))
    method: Literal["email", "phone", "other"] = "email"
    device: Literal["desktop", "mobile", "tablet"] = "desktop"


class Profile(BaseModel):
    region: Literal["all", *REGIONS]
    sectors: list[Literal[*SECTORS]] = Field(min_length=1, max_length=len(SECTORS))

    @model_validator(mode="after")
    def unique_sectors(self):
        if len(set(self.sectors)) != len(self.sectors):
            raise ValueError("Повтор направления")
        return self


def current(token):
    account = clients.get(token or "")
    if account is None:
        raise HTTPException(409, "Сначала зарегистрируйте учебную компанию.")
    return account


def deliver(account, kind, properties=None):
    item = account.pending.setdefault(kind, {
        "external_id": account.external_id, "external_event_id": f"{account.external_id}-{kind}",
        "scenario_version": "v2", "event_type": kind,
        "occurred_at": datetime.now(timezone.utc).isoformat(), "properties": properties or {},
    })
    key = os.getenv("LIVE_SOURCE_KEY")
    if not key:
        raise HTTPException(503, "Настройте ключ и источник браузерного имитатора.")
    try:
        with httpx.Client(timeout=8, trust_env=False) as client:
            response = client.post(os.environ.get("API_URL", "http://backend:8000/api/v1") + "/events/batch",
                                   json={"events": [item]}, headers={"X-Source-Key": key})
            response.raise_for_status()
            report = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "Activation AI пока недоступен. Повторите это действие.") from None
    if report.get("accepted", 0) + report.get("duplicate", 0) != 1:
        raise HTTPException(502, "Activation AI отклонил событие. Проверьте настройку источника.")
    return item["properties"]


def view(account=None):
    if account is None:
        return {"stage": "new"}
    return dict(stage=account.stage, company=account.company, external_id=account.external_id,
                profile=account.profile, collection=account.collection)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def index():
    return FileResponse(web / "index.html")


@app.get("/demo")
def state(response: Response, token: Session = None):
    with lock:
        if token is None:
            response.set_cookie(COOKIE, token_urlsafe(24), httponly=True, samesite="strict")
        return dict(view(clients.get(token or "")), companies=COMPANIES, regions=REGIONS, sectors=SECTORS,
                    analytics=os.getenv("ANALYTICS_URL", "http://localhost:18080"))


@app.post("/demo/register")
def register(body: Registration, token: Session = None):
    with lock:
        account = clients.get(token or "")
        if account and account.stage != "new":
            return view(account)
        if account is None:
            if token is None:
                raise HTTPException(409, "Обновите страницу для начала демонстрации.")
            account = Client(external_id="browser-" + token_urlsafe(12), company=COMPANIES[body.company])
            clients[token] = account
        deliver(account, "registration", dict(registration_method=body.method, device_type=body.device,
                                               acquisition_source="organic", company=account.company))
        account.stage = "registered"
        return view(account)


@app.post("/demo/login")
def login(token: Session = None):
    with lock:
        account = current(token)
        if account.stage == "registered":
            deliver(account, "first_login")
            account.stage = "signed_in"
        elif account.stage == "new":
            raise HTTPException(409, "Завершите регистрацию.")
        return view(account)


@app.post("/demo/profile")
def save_profile(body: Profile, token: Session = None):
    with lock:
        account = current(token)
        if account.stage in {"profile", "received"}:
            return view(account)
        if account.stage != "signed_in":
            raise HTTPException(409, "Войдите в учебный сервис.")
        profile = deliver(account, "profile_saved", body.model_dump())
        deliver(account, "interests_selected", {"sectors": profile["sectors"]})
        account.profile = profile
        account.stage = "profile"
        return view(account)


@app.post("/demo/collection")
def collection(token: Session = None):
    with lock:
        account = current(token)
        if account.stage == "received":
            return view(account)
        if account.stage != "profile" or account.profile is None:
            raise HTTPException(409, "Сохраните профиль компании и направления.")
        demo_today = (datetime.now(timezone.utc) - clock_shift()).date()
        rows = matching_tenders(account.profile["sectors"], account.profile["region"], demo_today)
        if not rows:
            raise HTTPException(409, "По этому профилю нет подходящих тендеров.")
        deliver(account, "collection_requested")
        deliver(account, "collection_received", {"tender_count": len(rows)})
        account.collection = rows
        account.stage = "received"
        return view(account)


@app.post("/demo/reset")
def reset(response: Response, token: Session = None):
    with lock:
        clients.pop(token or "", None)
    response.set_cookie(COOKIE, token_urlsafe(24), httponly=True, samesite="strict")
    return view()
