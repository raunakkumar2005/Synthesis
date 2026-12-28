"""Sign-up, sign-in and sign-out."""
from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, StringConstraints

from ..accounts import SESSION_SECONDS, EmailTakenError, User
from ..services import Services
from .security import SESSION_COOKIE, ServicesDep, UserDep

MIN_PASSWORD = 10
router = APIRouter(prefix="/api/auth")


class Credentials(BaseModel):
    email: Annotated[str, StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    )]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


def _limit(services: Services, request: Request, email: str) -> None:
    client = request.client.host if request.client else "unknown"
    if not services.address_login_limit.allow(client) or not services.account_login_limit.allow(email):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again in 15 minutes.")


def _sign_in(services: Services, response: Response, user: User) -> dict[str, str]:
    response.set_cookie(
        SESSION_COOKIE, services.accounts.start_session(user), max_age=SESSION_SECONDS,
        httponly=True, samesite="lax", secure=services.settings.cookie_secure,
    )
    return {"email": user.email}


@router.get("/config")
async def config(services: ServicesDep) -> dict[str, bool]:
    return {"registration": services.settings.allow_registration}


@router.get("/me")
async def me(user: UserDep) -> dict[str, str]:
    return {"email": user.email}


@router.post("/register", status_code=201)
async def register(body: Credentials, request: Request, response: Response, services: ServicesDep) -> dict[str, str]:
    if not services.settings.allow_registration:
        raise HTTPException(status_code=403, detail="New accounts are turned off on this server.")
    if len(body.password) < MIN_PASSWORD:
        raise HTTPException(status_code=422, detail=f"Use a password with at least {MIN_PASSWORD} characters.")
    _limit(services, request, body.email)
    try:
        user = await asyncio.to_thread(services.accounts.register, body.email, body.password)
    except EmailTakenError:
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from None
    return _sign_in(services, response, user)


@router.post("/login")
async def login(body: Credentials, request: Request, response: Response, services: ServicesDep) -> dict[str, str]:
    _limit(services, request, body.email)
    user = await asyncio.to_thread(services.accounts.authenticate, body.email, body.password)
    if user is None:
        raise HTTPException(status_code=401, detail="That email and password don't match.")
    return _sign_in(services, response, user)


@router.post("/logout", status_code=204, response_model=None)
async def logout(request: Request, response: Response, services: ServicesDep) -> None:
    services.accounts.end_session(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE)
