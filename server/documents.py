"""Uploaded documents: extracted passages in SQLite, original PDFs on disk."""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .db import Database
from .models import Passage, Record
from .retrieval.extract import MAX_CHARS, UnreadableDocumentError, docx_passages, is_docx, is_pdf, pdf_passages
from .retrieval.passages import split_passages

MAX_PER_USER = 200


class DocumentStore:
    def __init__(self, db: Database, directory: Path) -> None:
        self._db = db
        self._directory = directory
        directory.mkdir(parents=True, exist_ok=True)

    def add(self, owner: str, name: str, data: bytes, project_id: str | None = None) -> dict[str, Any]:
        """Extract and store a PDF, Word or plain-text file. Blocking."""
        if self._db.execute("SELECT COUNT(*) FROM documents WHERE owner = ?", owner)[0][0] >= MAX_PER_USER:
            raise UnreadableDocumentError(f"You can store up to {MAX_PER_USER} documents. Remove some first.")
        document_id = uuid.uuid4().hex
        pages = None
        if is_pdf(data):
            passages = pdf_passages(data)
            pages = max((passage.page or 0 for passage in passages), default=None)
        elif is_docx(data):
            passages = docx_passages(data)
        else:
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = "\x00"
            if "\x00" in text or len(text) > MAX_CHARS:
                raise UnreadableDocumentError("Only PDF, Word (.docx) and plain-text files can be read.")
            passages = split_passages(text)
        if not passages:
            raise UnreadableDocumentError("This file has no text in it.")
        path = self._path(document_id) if pages is not None else None
        try:
            if path is not None:
                path.write_bytes(data)
            rows = self._db.execute(
                "INSERT INTO documents (id, owner, name, created_at, pages, passages, project_id) "
                "SELECT ?, ?, ?, ?, ?, ?, ? WHERE (SELECT COUNT(*) FROM documents WHERE owner = ?) < ? RETURNING id",
                document_id, owner, name, time.time(), pages, json.dumps([asdict(passage) for passage in passages]),
                project_id, owner, MAX_PER_USER,
            )
            if not rows:
                raise UnreadableDocumentError(f"You can store up to {MAX_PER_USER} documents. Remove some first.")
        except Exception:
            if path is not None:
                path.unlink(missing_ok=True)
            raise
        return {"id": document_id, "name": name, "pages": pages, "project_id": project_id}

    def list(self, owner: str) -> list[dict[str, Any]]:
        rows = self._db.execute("SELECT id, name, pages, project_id FROM documents WHERE owner = ? ORDER BY created_at DESC", owner)
        return [dict(zip(("id", "name", "pages", "project_id"), row)) for row in rows]

    def move(self, document_id: str, owner: str, project_id: str | None) -> bool:
        """Put a document into a project, or take it out of one."""
        return bool(self._db.execute(
            "UPDATE documents SET project_id = ? WHERE id = ? AND owner = ? RETURNING id", project_id, document_id, owner
        ))

    def record(self, document_id: str, owner: str) -> Record | None:
        """The document as citable evidence, only if it belongs to this account."""
        rows = self._db.execute(
            "SELECT name, pages, passages FROM documents WHERE id = ? AND owner = ?", document_id, owner
        )
        if not rows:
            return None
        name, pages, passages = rows[0]
        return Record(
            title=name, url="local://document", source_type="submitted_document", access="full_text",
            passages=[Passage(**passage) for passage in json.loads(passages)],
            document_id=document_id if pages else None,  # only PDFs can be opened later
            key=document_id,
        )

    def pdf_path(self, document_id: str, owner: str) -> Path | None:
        rows = self._db.execute("SELECT id FROM documents WHERE id = ? AND owner = ? AND pages IS NOT NULL", document_id, owner)
        path = self._path(rows[0][0]) if rows else None
        return path if path and path.exists() else None

    def delete(self, document_id: str, owner: str) -> bool:
        rows = self._db.execute("DELETE FROM documents WHERE id = ? AND owner = ? RETURNING id", document_id, owner)
        if rows:
            self._path(rows[0][0]).unlink(missing_ok=True)
        return bool(rows)

    def _path(self, document_id: str) -> Path:
        return self._directory / f"{document_id}.pdf"
