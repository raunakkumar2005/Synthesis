"""Uploading, listing, opening and removing a user's documents."""
from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse

from ..retrieval.extract import UnreadableDocumentError
from ..retrieval.fetch import MAX_BYTES
from .security import ServicesDep, UserDep

router = APIRouter(prefix="/api/documents")


async def read_body(request: Request) -> bytes:
    """The request body is the file itself."""
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BYTES:
            raise HTTPException(status_code=413, detail=f"Files can be up to {MAX_BYTES // 1_000_000} MB.")
        body.extend(chunk)
    return bytes(body)


@router.post("", status_code=201)
async def upload(
    request: Request, services: ServicesDep, user: UserDep, name: Annotated[str, Query(min_length=1, max_length=255)],
    project_id: Annotated[str | None, Query(max_length=64)] = None,
) -> dict[str, Any]:
    if project_id and services.projects.get(project_id, user.id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    body = await read_body(request)
    try:
        return await asyncio.to_thread(services.documents.add, user.id, name, body, project_id)
    except UnreadableDocumentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("")
async def list_documents(services: ServicesDep, user: UserDep) -> dict[str, Any]:
    return {"documents": services.documents.list(user.id)}


@router.get("/{document_id}/file")
async def open_file(document_id: str, services: ServicesDep, user: UserDep) -> FileResponse:
    path = services.documents.pdf_path(document_id, user.id)
    if path is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return FileResponse(
        path, media_type="application/pdf",
        headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff", "Cache-Control": "private"},
    )


@router.delete("/{document_id}", status_code=204, response_model=None)
async def remove(document_id: str, services: ServicesDep, user: UserDep) -> None:
    if not services.documents.delete(document_id, user.id):
        raise HTTPException(status_code=404, detail="Document not found")
