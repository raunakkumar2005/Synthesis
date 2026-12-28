"""Keeping a report up to date, and what has happened since the user last looked."""
from __future__ import annotations

import time
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..analyses.runner import RequestError
from ..models import Job
from .analyses import check_limits
from .security import ServicesDep, UserDep

router = APIRouter(prefix="/api")


class Interval(BaseModel):
    days: Literal[7, 30, 90]


def _job(services: ServicesDep, job_id: str, owner: str) -> Job:
    job = services.store.get(job_id, owner)
    if job is None:
        raise HTTPException(status_code=404, detail="Research job not found")
    return job


def _state(services: ServicesDep, job_id: str, owner: str) -> dict[str, Any]:
    watch = services.reviews.watches.get(job_id, owner)
    return {
        "watch": watch.public() if watch else None,
        "updates": [
            {
                **update.summary(), "papers": len(update.result.get("sources", [])),
                "retractions": len(update.result.get("retractions", [])),
                "challenges": sum(effect["verdict"] == "contradicted" for effect in update.result.get("effects") or []),
            }
            for update in services.reviews.updates(job_id, owner)[:24]
        ],
    }


@router.get("/reviews/{job_id}")
async def get_review(job_id: str, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    _job(services, job_id, user.id)
    return _state(services, job_id, user.id)


@router.put("/reviews/{job_id}")
async def watch_report(job_id: str, body: Interval, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    """Turn updates on, or change how often."""
    job = _job(services, job_id, user.id)
    try:
        watch = services.reviews.watch(job, body.days)
    except RequestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if watch.next_run <= time.time():
        try:
            check_limits(services, user.id)
            services.reviews.start(job)
        except (HTTPException, RequestError):
            pass  # busy; the schedule will start it soon
    return _state(services, job_id, user.id)


@router.delete("/reviews/{job_id}", status_code=204, response_model=None)
async def stop_watching(job_id: str, services: ServicesDep, user: UserDep) -> None:
    if not services.reviews.watches.remove(job_id, user.id):
        raise HTTPException(status_code=404, detail="Not found")


@router.post("/reviews/{job_id}/check", status_code=202)
async def check_now(job_id: str, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    job = _job(services, job_id, user.id)
    check_limits(services, user.id)
    try:
        services.reviews.start(job)
    except RequestError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return _state(services, job_id, user.id)


@router.post("/reviews/{job_id}/read", status_code=204, response_model=None)
async def mark_read(job_id: str, services: ServicesDep, user: UserDep) -> None:
    services.reviews.watches.mark_read(job_id, user.id)


@router.get("/news")
async def news(services: ServicesDep, user: UserDep) -> dict[str, Any]:
    """Unopened review updates and unread comments."""
    items = []
    for watch in services.reviews.watches.list(user.id):
        job = services.store.get(watch.job_id, user.id) if watch.unread else None
        update = services.analyses.get(watch.unread, user.id) if job else None
        if job and update:
            items.append({
                "kind": "update", "id": update.id, "title": job.query, "papers": len(update.result.get("sources", [])),
                "retractions": len(update.result.get("retractions", [])),
            })
    for target, count in services.shares.unread(user.id):
        place, _, target_id = target.partition(":")
        if place == "job":
            title = job.query if (job := services.store.get(target_id, user.id)) else None
        else:
            title = draft.title if (draft := services.analyses.get(target_id, user.id)) else None
        if title:
            items.append({"kind": "report_comments" if place == "job" else "draft_comments", "id": target_id, "title": title, "count": count})
    return {"items": items}
