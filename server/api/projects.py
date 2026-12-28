"""Projects, and moving things into them."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, StringConstraints

from ..analyses.corpus import distinct
from ..reports.references import to_bibtex, to_ris
from .security import ServicesDep, UserDep

router = APIRouter(prefix="/api")
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
MAX_PROJECTS = 200


class NewProject(BaseModel):
    name: Name


class ProjectChanges(BaseModel):
    name: Name | None = None
    notes: Annotated[str, StringConstraints(max_length=50_000)] | None = None


class Placement(BaseModel):
    project_id: Annotated[str, StringConstraints(max_length=64)] | None


def require_project(services: ServicesDep, project_id: str | None, owner: str) -> dict[str, Any] | None:
    """The project, or None if none was named. 404 for a missing one or someone else's."""
    if project_id is None:
        return None
    project = services.projects.get(project_id, owner)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.get("/projects")
async def list_projects(services: ServicesDep, user: UserDep) -> dict[str, Any]:
    return {"projects": services.projects.list(user.id)}


@router.post("/projects", status_code=201)
async def create_project(body: NewProject, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    if len(services.projects.list(user.id)) >= MAX_PROJECTS:
        raise HTTPException(status_code=409, detail=f"You can have up to {MAX_PROJECTS} projects.")
    return services.projects.add(user.id, body.name)


@router.get("/projects/{project_id}")
async def get_project(project_id: str, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    project = require_project(services, project_id, user.id)
    return {
        **project,
        "runs": [job.summary() for job in services.store.in_project(project_id, user.id)],
        "documents": [item for item in services.documents.list(user.id) if item["project_id"] == project_id],
        "analyses": [analysis.summary() for analysis in services.analyses.list(user.id, project_id=project_id)],
    }


@router.patch("/projects/{project_id}", status_code=204, response_model=None)
async def update_project(project_id: str, body: ProjectChanges, services: ServicesDep, user: UserDep) -> None:
    if not services.projects.update(project_id, user.id, body.name, body.notes):
        raise HTTPException(status_code=404, detail="Project not found")


@router.delete("/projects/{project_id}", status_code=204, response_model=None)
async def delete_project(project_id: str, services: ServicesDep, user: UserDep) -> None:
    if not services.projects.delete(project_id, user.id):
        raise HTTPException(status_code=404, detail="Project not found")
    services.store.forget_project(project_id)


@router.get("/projects/{project_id}/references.{extension}")
async def project_references(project_id: str, extension: str, services: ServicesDep, user: UserDep) -> Response:
    """Every paper cited by the reports in this project."""
    require_project(services, project_id, user.id)
    cited = [source for job in services.store.in_project(project_id, user.id) for source in job.cited_sources()]
    return references_response(distinct(cited), extension, "project-references")


def references_response(records: list[Any], extension: str, name: str) -> Response:
    writers = {"bib": (to_bibtex, "application/x-bibtex"), "ris": (to_ris, "application/x-research-info-systems")}
    if extension not in writers:
        raise HTTPException(status_code=404, detail="Unknown file type")
    write, media_type = writers[extension]
    return Response(write(records), media_type=media_type, headers=attachment(f"{name}.{extension}"))


def attachment(name: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "private"}


@router.patch("/research/{item_id}", status_code=204, response_model=None)
async def move_run(item_id: str, body: Placement, services: ServicesDep, user: UserDep) -> None:
    _move(services.store, item_id, body, services, user)


@router.patch("/documents/{item_id}", status_code=204, response_model=None)
async def move_document(item_id: str, body: Placement, services: ServicesDep, user: UserDep) -> None:
    _move(services.documents, item_id, body, services, user)


@router.patch("/analyses/{item_id}", status_code=204, response_model=None)
async def move_analysis(item_id: str, body: Placement, services: ServicesDep, user: UserDep) -> None:
    _move(services.analyses, item_id, body, services, user)


def _move(store: Any, item_id: str, body: Placement, services: ServicesDep, user: UserDep) -> None:
    require_project(services, body.project_id, user.id)
    if not store.move(item_id, user.id, body.project_id):
        raise HTTPException(status_code=404, detail="Not found")
