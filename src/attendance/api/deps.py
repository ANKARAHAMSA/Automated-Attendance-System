"""Shared request dependencies."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from attendance import preferences
from attendance.db import LoginSession, Person
from attendance.preferences import Preferences
from attendance.security import COOKIE, find_session
from attendance.services import Services


def get_services(request: Request) -> Services:
    return request.app.state.services


ServicesDep = Annotated[Services, Depends(get_services)]


def get_db(services: ServicesDep) -> Iterator[Session]:
    with services.session() as db:
        yield db


Db = Annotated[Session, Depends(get_db)]


def any_session(db: Db, token: Annotated[str | None, Cookie(alias=COOKIE)] = None) -> LoginSession:
    session = find_session(db, token)
    if session is None:
        raise HTTPException(401, "Sign in to continue.")
    return session


SignedIn = Annotated[LoginSession, Depends(any_session)]


def admin_session(session: SignedIn) -> LoginSession:
    if session.scope != "admin":
        raise HTTPException(403, "This screen is locked to the kiosk.")
    return session


AdminSession = Annotated[LoginSession, Depends(admin_session)]


def get_prefs(db: Db) -> Preferences:
    return preferences.load(db)


Prefs = Annotated[Preferences, Depends(get_prefs)]


def get_person(person_id: int, db: Db) -> Person:
    person = db.get(Person, person_id)
    if person is None:
        raise HTTPException(404, "That person no longer exists.")
    return person


PersonDep = Annotated[Person, Depends(get_person)]
