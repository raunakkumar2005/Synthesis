"""HTTP and WebSocket endpoints."""
from __future__ import annotations

import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

from ..llm.client import LOCAL_FALLBACK
from ..models import Job, ResearchRequest
from ..pipeline import final_event
from ..reports.latex import report_to_latex
from ..reports.word import report_to_docx
from ..services import Services
from .projects import attachment, references_response, require_project
from .security import ServicesDep, UserDep, get_services, optional_user

router = APIRouter(prefix="/api")


def _job_or_404(services: Services, job_id: str, owner: str) -> Job:
    job = services.store.get(job_id, owner)
    if job is None:
        raise HTTPException(status_code=404, detail="Research job not found")
    return job


@router.get("/health")
async def health(services: ServicesDep) -> dict[str, Any]:
    search = services.web_search.providers
    return {
        "status": "ok",
        "model": services.reranker.mode,
        "llm_provider_order": services.llm.provider_order or [LOCAL_FALLBACK],
        "llm_configured": services.llm.configured,
        "scholarly_databases": services.scholar.providers,
        "web_search_configured": bool(search),
        "web_search_provider": search[0] if search else "none",
    }


@router.post("/research", status_code=202)
async def create_research(body: ResearchRequest, services: ServicesDep, user: UserDep) -> dict[str, str]:
    require_project(services, body.project_id, user.id)
    uploads = [services.documents.record(document_id, user.id) for document_id in dict.fromkeys(body.document_ids)]
    if None in uploads:
        raise HTTPException(status_code=404, detail="One of the attached documents no longer exists.")
    if services.store.active_count >= services.settings.max_active_jobs:
        raise HTTPException(status_code=503, detail="Too many research runs in progress. Try again shortly.")
    if not services.hourly_limit.allow(user.id):
        raise HTTPException(status_code=429, detail="Hourly research limit reached. Try again later.")
    job = Job(id=f"syn-{uuid.uuid4().hex}", query=body.query, owner=user.id, project_id=body.project_id)
    services.store.add(job)
    services.start(job, body, uploads)
    return {"jobId": job.id}


@router.get("/research/{job_id}")
async def get_research(job_id: str, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    return _job_or_404(services, job_id, user.id).public()


@router.get("/research/{job_id}/report.{extension}")
async def export_report(job_id: str, extension: str, services: ServicesDep, user: UserDep) -> Response:
    """The report as LaTeX (tex) or Word (docx), or its references as BibTeX (bib) or RIS (ris)."""
    job = _job_or_404(services, job_id, user.id)
    if job.report is None:
        raise HTTPException(status_code=409, detail="Report not ready yet")
    if extension == "tex":
        return Response(report_to_latex(job.report), media_type="application/x-tex", headers=attachment("report.tex"))
    if extension == "docx":
        return Response(
            await asyncio.to_thread(report_to_docx, job.report), headers=attachment("report.docx"),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    return references_response(job.cited_sources(), extension, "references")


@router.get("/research")
async def list_research(services: ServicesDep, user: UserDep) -> dict[str, Any]:
    """Summaries of the account's most recent runs, newest first."""
    return {"runs": [job.summary() for job in services.store.recent(user.id)]}


async def _wait_for_disconnect(websocket: WebSocket) -> None:
    while (await websocket.receive())["type"] != "websocket.disconnect":
        pass


@router.websocket("/research/{job_id}/stream")
async def stream_research(websocket: WebSocket, job_id: str) -> None:
    user = optional_user(websocket)
    job = get_services(websocket).store.get(job_id, user.id) if user else None
    if job is None:
        await websocket.close(code=4404)
        return
    await websocket.accept()
    queue: asyncio.Queue = asyncio.Queue()
    job.subscribers.add(queue)
    # Captured with the subscription, so no event falls between the two.
    snapshot, already_finished = job.public(), job.finished
    disconnect = asyncio.create_task(_wait_for_disconnect(websocket))
    pending_event = None
    try:
        await websocket.send_json({"type": "snapshot", "job": snapshot})
        if already_finished:
            await websocket.send_json(final_event(job))
            await websocket.close()
            return
        while True:
            pending_event = asyncio.create_task(queue.get())
            done, _ = await asyncio.wait({pending_event, disconnect}, return_when=asyncio.FIRST_COMPLETED)
            if disconnect in done:
                return
            event = pending_event.result()
            await websocket.send_json(event)
            if event["type"] in {"complete", "error"}:
                await websocket.close()
                return
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        job.subscribers.discard(queue)
        tasks = [task for task in (disconnect, pending_event) if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
