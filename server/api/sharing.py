"""Supervisor links. A visitor holding a link can read one item and comment on it, and nothing else."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, StringConstraints

from ..services import Services
from ..sharing import MAX_COMMENTS, Share
from .security import ServicesDep, UserDep

router = APIRouter(prefix="/api")
Target = Annotated[str, StringConstraints(max_length=100, pattern=r"^(job|audit):[\w-]+$")]
TargetQuery = Annotated[str, Query(max_length=100, pattern=r"^(job|audit):[\w-]+$")]
INVALID = "This link has expired or been turned off. Ask the person who sent it for a new one."


class NewShare(BaseModel):
    target: Target
    days: Literal[30, 90, 365] = 90


class NewComment(BaseModel):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    anchor: int | None = None  # position in the item's list of claims


class OwnerComment(NewComment):
    target: Target


class VisitorComment(NewComment):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class CommentState(BaseModel):
    resolved: bool


def _without_files(source: dict[str, Any] | None) -> dict[str, Any] | None:
    """Uploaded files stay private, so a visitor gets no id for them."""
    return {**source, "document_id": None} if source else None


def _item(services: Services, target: str, owner: str) -> dict[str, Any] | None:
    """What a link shows, or None if there is nothing to show. Built field by field, so new private data is never included by accident."""
    place, _, target_id = target.partition(":")
    if place == "job":
        job = services.store.get(target_id, owner)
        if job is None or not job.finished or not job.report:
            return None
        data = job.public()
        sources = []
        for source in data["sources"]:
            shown = {name: value for name, value in _without_files(source).items() if name != "key"}  # `key` is a file's id
            if source["source_type"] == "submitted_document":
                shown["passages"] = []  # the quotations in the claims are enough
            sources.append(shown)
        return {
            "kind": "report", "title": job.query, "created_at": job.created_at, "claims": job.report.get("claims", []),
            "job": {name: data[name] for name in ("id", "query", "status", "stage", "report", "created_at")} | {"sources": sources},
        }
    analysis = services.analyses.get(target_id, owner)
    if analysis is None or analysis.kind != "audit" or not analysis.result.get("checked"):
        return None
    result = analysis.result
    return {
        "kind": "draft", "title": analysis.title, "created_at": analysis.created_at, "claims": result["claims"],
        "result": {**result, "references": [
            {**reference, "document": None, "source": _without_files(reference["source"])} for reference in result["references"]
        ]},
    }


def _owned_item(services: Services, target: str, owner: str) -> dict[str, Any]:
    item = _item(services, target, owner)
    if item is None:
        raise HTTPException(status_code=404, detail="There is nothing to share here yet.")
    return item


def _add(services: Services, item: dict[str, Any], target: str, owner: str, author: str | None, comment: NewComment) -> list[dict[str, Any]]:
    excerpt = ""
    if comment.anchor is not None:
        if not 0 <= comment.anchor < len(item["claims"]):
            raise HTTPException(status_code=422, detail="That sentence no longer exists.")
        excerpt = item["claims"][comment.anchor]["text"]
    if not services.shares.comment(target, owner, author, comment.body, comment.anchor, excerpt):
        raise HTTPException(status_code=409, detail=f"This already has {MAX_COMMENTS} comments.")
    return services.shares.comments(target, owner)


# --- for the owner ---------------------------------------------------------------


def _public(share: Share | None) -> dict[str, Any]:
    return {"share": {"token": share.token, "expires_at": share.expires_at} if share else None}


@router.get("/shares")
async def get_share(target: TargetQuery, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    return _public(services.shares.current(target, user.id))


@router.post("/shares", status_code=201)
async def create_share(body: NewShare, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    _owned_item(services, body.target, user.id)
    return _public(services.shares.create(body.target, user.id, body.days))


@router.delete("/shares", status_code=204, response_model=None)
async def revoke_share(target: TargetQuery, services: ServicesDep, user: UserDep) -> None:
    if not services.shares.revoke(target, user.id):
        raise HTTPException(status_code=404, detail="Not found")


@router.get("/comments")
async def list_comments(target: TargetQuery, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    """The owner's comments. Listing them marks them as read."""
    comments = services.shares.comments(target, user.id)
    services.shares.mark_read(target, user.id)
    return {"comments": comments}


@router.post("/comments", status_code=201)
async def reply(body: OwnerComment, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    item = _owned_item(services, body.target, user.id)
    return {"comments": _add(services, item, body.target, user.id, None, body)}


@router.patch("/comments/{comment_id}", status_code=204, response_model=None)
async def resolve_comment(comment_id: str, body: CommentState, services: ServicesDep, user: UserDep) -> None:
    if not services.shares.resolve(comment_id, user.id, body.resolved):
        raise HTTPException(status_code=404, detail="Not found")


@router.delete("/comments/{comment_id}", status_code=204, response_model=None)
async def delete_comment(comment_id: str, services: ServicesDep, user: UserDep) -> None:
    if not services.shares.delete_comment(comment_id, user.id):
        raise HTTPException(status_code=404, detail="Not found")


# --- for a visitor with a link -----------------------------------------------------


def _visit(services: ServicesDep, x_share_token: Annotated[str, Header(max_length=200)]) -> Share:
    """The link's token comes in a header, so that it does not end up in server logs."""
    share = services.shares.open(x_share_token)
    if share is None:
        raise HTTPException(status_code=404, detail=INVALID)
    return share


ShareDep = Annotated[Share, Depends(_visit)]


def _shared_item(services: Services, share: Share) -> dict[str, Any]:
    item = _item(services, share.target, share.owner)
    if item is None:
        raise HTTPException(status_code=404, detail=INVALID)
    return item


@router.get("/shared")
async def view_shared(share: ShareDep, services: ServicesDep, response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    item = _shared_item(services, share)
    del item["claims"]  # already inside the report or result
    return {**item, "expires_at": share.expires_at, "comments": services.shares.comments(share.target, share.owner)}


@router.post("/shared/comments", status_code=201)
async def comment_on_shared(body: VisitorComment, share: ShareDep, services: ServicesDep) -> dict[str, Any]:
    if not services.comment_limit.allow(share.token):
        raise HTTPException(status_code=429, detail="Too many comments in the last hour. Try again later.")
    return {"comments": _add(services, _shared_item(services, share), share.target, share.owner, body.name, body)}
