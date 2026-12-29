"""First-run setup, sign-in, and locking a screen to the kiosk."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, func, select

from attendance import preferences
from attendance.api.deps import AdminSession, Db, ServicesDep, SignedIn
from attendance.db import Admin, LoginSession
from attendance.security import COOKIE, check_password, find_session, hash_password, start_session

router = APIRouter(prefix="/api/auth", tags=["auth"])

Username = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=2, max_length=40)
]
NewPassword = Annotated[str, Field(min_length=8, max_length=200)]
AnyPassword = Annotated[str, Field(max_length=200)]


class SetupIn(BaseModel):
    organisation: Annotated[str, Field(max_length=80)] = ""
    username: Username
    password: NewPassword


class SignInIn(BaseModel):
    username: Username
    password: AnyPassword


class UnlockIn(BaseModel):
    password: AnyPassword


class PasswordIn(BaseModel):
    current: AnyPassword
    new: NewPassword


def _needs_setup(db) -> bool:
    return db.scalar(select(func.count()).select_from(Admin)) == 0


def _set_cookie(request: Request, response: Response, token: str, days: int) -> None:
    response.set_cookie(COOKIE, token, max_age=days * 86400, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https")  # fmt: skip


def _verify(services, request: Request, admin: Admin | None, password: str, wrong: str) -> None:
    key = request.client.host if request.client else "unknown"
    if services.throttle.blocked(key):
        raise HTTPException(429, "Too many tries. Wait five minutes, then try again.")
    if not check_password(admin, password):
        services.throttle.failed(key)
        raise HTTPException(400, wrong)
    services.throttle.clear(key)


@router.get("/state")
def state(request: Request, db: Db) -> dict:
    """What the app should open on. Works without signing in."""
    session = find_session(db, request.cookies.get(COOKIE))
    return {
        "needs_setup": _needs_setup(db),
        "username": session.admin.username if session else None,
        "scope": session.scope if session else None,
        "organisation": preferences.load(db).organisation,
    }


@router.post("/setup", status_code=201)
def setup(body: SetupIn, request: Request, response: Response, db: Db, services: ServicesDep):
    if not _needs_setup(db):
        raise HTTPException(409, "This is already set up. Sign in instead.")
    admin = Admin(username=body.username, password_hash=hash_password(body.password))
    db.add(admin)
    db.commit()
    prefs = preferences.load(db)
    prefs.organisation = body.organisation.strip()
    # Carry on checking ID cards for anyone who already has a trained model in place.
    if services.id_model.problem is None:
        prefs.id_check = "model"
    preferences.save(db, prefs)
    days = services.config.session_days
    _set_cookie(request, response, start_session(db, admin, days), days)
    return {"ok": True}


@router.post("/sign-in")
def sign_in(body: SignInIn, request: Request, response: Response, db: Db, services: ServicesDep):
    admin = db.scalar(select(Admin).where(Admin.username == body.username))
    _verify(services, request, admin, body.password, "Wrong username or password.")
    days = services.config.session_days
    _set_cookie(request, response, start_session(db, admin, days), days)
    return {"ok": True}


@router.post("/sign-out")
def sign_out(session: AdminSession, response: Response, db: Db):
    db.delete(session)
    db.commit()
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.post("/lock")
def lock(session: AdminSession, db: Db):
    """Limits this browser to the kiosk, so the door screen can't open anything else."""
    session.scope = "kiosk"
    db.commit()
    return {"ok": True}


@router.post("/unlock")
def unlock(body: UnlockIn, request: Request, session: SignedIn, db: Db, services: ServicesDep):
    _verify(services, request, session.admin, body.password, "Wrong password.")
    session.scope = "admin"
    db.commit()
    return {"ok": True}


@router.post("/password")
def change_password(
    body: PasswordIn, request: Request, session: AdminSession, db: Db, services: ServicesDep
):
    _verify(services, request, session.admin, body.current, "Your current password is wrong.")
    session.admin.password_hash = hash_password(body.new)
    # Signs out every other browser.
    db.execute(
        delete(LoginSession).where(
            LoginSession.admin_id == session.admin_id,
            LoginSession.token_hash != session.token_hash,
        )
    )
    db.commit()
    return {"ok": True}
