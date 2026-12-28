from __future__ import annotations

import json

import pytest

from server.config import Settings
from server.llm.parsing import parse_json_object
from server.models import Passage, Source


@pytest.fixture
def settings(tmp_path) -> Settings:
    """Offline settings: no keys, no model, no Wikipedia, temporary database."""
    return Settings(database_path=tmp_path / "test.db", reranker_enabled=False, wikipedia_enabled=False, scholar_enabled=False)


@pytest.fixture
def sources() -> list[Source]:
    return [
        Source(id=f"s{i}", title=f"Paper {i}", url=f"https://example.org/{i}", source_type="scholarly", access="abstract",
               passages=[Passage(f"Finding {i}")])
        for i in (1, 2, 3)
    ]


class FakeLLM:
    """Returns a canned response per stage; None simulates an unreachable model."""

    def __init__(self, **responses: object) -> None:
        self.responses = responses
        self.prompts: dict[str, str] = {}

    async def complete(self, prompt: str, stage: str) -> tuple[str | None, str]:
        self.prompts[stage] = prompt
        response = self.responses.get(stage)
        if response is None:
            return None, "local fallback"
        return response if isinstance(response, str) else json.dumps(response), "fake:model"

    async def complete_validated(self, prompt, stage, validate):
        text, provider = await self.complete(prompt, stage)
        raw = parse_json_object(text)
        result = validate(raw) if raw is not None else None
        return (result, provider) if result is not None else (None, "local fallback")


def make_pdf(pages: list[str]) -> bytes:
    """A minimal text PDF, one string per page."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        lines = " ".join(f"({line}) Tj 0 -14 Td" for line in text.split("\n"))
        stream = f"BT /F1 11 Tf 40 780 Td {lines} ET"
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {len(objects)} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>"
        )
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>"
    body, offsets = "%PDF-1.4\n", []
    for number, content in enumerate(objects, start=1):
        offsets.append(len(body))
        body += f"{number} 0 obj\n{content}\nendobj\n"
    table = "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    size = len(objects) + 1
    return (
        f"{body}xref\n0 {size}\n0000000000 65535 f \n{table}trailer\n<< /Size {size} /Root 1 0 R >>\n"
        f"startxref\n{len(body)}\n%%EOF"
    ).encode("latin-1")
