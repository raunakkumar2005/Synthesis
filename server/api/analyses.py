"""Draft audits, evidence tables, disagreement maps and viva practice."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, StringConstraints

from ..analyses.evidence_table import table_to_csv
from ..analyses.runner import RequestError
from ..analyses.store import Analysis
from ..retrieval.extract import UnreadableDocumentError
from .documents import read_body
from .projects import attachment, require_project
from .security import ServicesDep, UserDep

router = APIRouter(prefix="/api")
Id = Annotated[str, StringConstraints(max_length=64)]


class NewAnalysis(BaseModel):
    kind: Literal["table", "map", "viva"]
    target: Annotated[str, StringConstraints(max_length=100, pattern=r"^(job|project|audit):[\w-]+$")]


class AuditStart(BaseModel):
    document_ids: list[Id] = Field(default_factory=list, max_length=100)
    chosen: dict[Id, Id] = Field(default_factory=dict, max_length=300)  # reference id -> document id
    online: bool = True


class Answer(BaseModel):
    question: int
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=6000)]


def _get(services: ServicesDep, analysis_id: str, owner: str) -> Analysis:
    analysis = services.analyses.get(analysis_id, owner)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Not found")
    return analysis


def check_limits(services: ServicesDep, owner: str) -> None:
    if services.runner.active_count >= services.settings.max_active_jobs:
        raise HTTPException(status_code=503, detail="Too many analyses in progress. Try again shortly.")
    if not services.hourly_limit.allow(owner):
        raise HTTPException(status_code=429, detail="Hourly limit reached. Try again later.")


@router.post("/audits", status_code=201)
async def add_draft(
    request: Request, services: ServicesDep, user: UserDep, name: Annotated[str, Query(min_length=1, max_length=255)],
    project_id: Annotated[str | None, Query(max_length=64)] = None,
) -> dict[str, Any]:
    """Read a draft and link its citations. Nothing is sent anywhere until it is started."""
    require_project(services, project_id, user.id)
    try:
        return (await services.runner.add_draft(user.id, name, await read_body(request), project_id)).public()
    except UnreadableDocumentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.post("/audits/{analysis_id}/start", status_code=202)
async def start_audit(analysis_id: str, body: AuditStart, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    analysis = _get(services, analysis_id, user.id)
    if analysis.kind != "audit":
        raise HTTPException(status_code=404, detail="Not found")
    if analysis.status == "running":
        raise HTTPException(status_code=409, detail="This draft is already being checked.")
    check_limits(services, user.id)
    try:
        services.runner.start_audit(analysis, body.document_ids, body.chosen, body.online)
    except RequestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return analysis.public()


@router.post("/analyses", status_code=202)
async def create_analysis(body: NewAnalysis, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    check_limits(services, user.id)
    try:
        return services.runner.create(user.id, body.kind, body.target).public()
    except RequestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except LookupError:
        raise HTTPException(status_code=404, detail="Not found") from None


@router.get("/analyses")
async def list_analyses(
    services: ServicesDep, user: UserDep, target: Annotated[str | None, Query(max_length=100)] = None,
    kind: Annotated[str | None, Query(max_length=20)] = None,
) -> dict[str, Any]:
    return {"analyses": [analysis.summary() for analysis in services.analyses.list(user.id, target=target, kind=kind)]}


@router.get("/analyses/{analysis_id}")
async def get_analysis(analysis_id: str, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    return _get(services, analysis_id, user.id).public()


@router.delete("/analyses/{analysis_id}", status_code=204, response_model=None)
async def delete_analysis(analysis_id: str, services: ServicesDep, user: UserDep) -> None:
    if not services.analyses.delete(analysis_id, user.id):
        raise HTTPException(status_code=404, detail="Not found")
    services.runner.stop(analysis_id)
    services.shares.forget(f"audit:{analysis_id}", user.id)


@router.get("/analyses/{analysis_id}/table.csv")
async def download_table(analysis_id: str, services: ServicesDep, user: UserDep) -> Response:
    analysis = _get(services, analysis_id, user.id)
    if analysis.kind != "table" or "rows" not in analysis.result:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(table_to_csv(analysis.result), media_type="text/csv; charset=utf-8", headers=attachment("evidence-table.csv"))


@router.post("/analyses/{analysis_id}/answers")
async def answer_question(analysis_id: str, body: Answer, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    analysis = _get(services, analysis_id, user.id)
    if not services.answer_limit.allow(user.id):
        raise HTTPException(status_code=429, detail="Hourly limit for viva answers reached. Try again later.")
    try:
        return (await services.runner.answer(analysis, body.question, body.answer)).public()
    except RequestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except LookupError:
        raise HTTPException(status_code=404, detail="Not found") from None
