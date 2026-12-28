"""Who is calling, and whether the call came from an allowed site."""
from __future__ import annotations

from typing import Annotated
from urllib.parse import urlparse

from fastapi import Depends, HTTPException
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from ..accounts import User
from ..services import Services

SESSION_COOKIE = "synthesis_session"


def get_services(connection: HTTPConnection) -> Services:
    return connection.app.state.services


def optional_user(connection: HTTPConnection) -> User | None:
    return get_services(connection).accounts.session_user(connection.cookies.get(SESSION_COOKIE))


def current_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    return user


ServicesDep = Annotated[Services, Depends(get_services)]
UserDep = Annotated[User, Depends(current_user)]


class OriginCheck:
    """Rejects changes and WebSockets started by other websites using a visitor's cookie."""

    def __init__(self, app: ASGIApp, allowed: frozenset[str]) -> None:
        self._app = app
        self._allowed = allowed

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket" or (scope["type"] == "http" and scope["method"] not in {"GET", "HEAD", "OPTIONS"}):
            connection = HTTPConnection(scope)
            origin = connection.headers.get("origin")
            if origin and origin not in self._allowed and urlparse(origin).netloc != connection.headers.get("host"):
                if scope["type"] == "websocket":
                    await receive()
                    await send({"type": "websocket.close", "code": 4403})
                else:
                    await JSONResponse({"detail": "This site is not allowed to use the API."}, 403)(scope, receive, send)
                return
        await self._app(scope, receive, send)
