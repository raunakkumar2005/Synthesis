"""Planner: decomposes a question into search angles."""
from __future__ import annotations

from dataclasses import dataclass

from ..llm.client import LLMClient
from ..llm.parsing import as_text, as_text_list, parse_json_object
from ..retrieval.text import tokens

PROMPT = """You are the planner in a research pipeline. Decompose this research question into three distinct, non-overlapping search angles that together would give thorough coverage of the topic (e.g. direct evidence, competing/alternative explanations, real-world implications or limitations). Also explain your reasoning for choosing exactly those three angles in 2-3 sentences, referencing the specific question, not generic boilerplate. For each angle also write one search query for an academic database such as PubMed or arXiv: 3 to 6 specific keywords, no filler words, no quotation marks or boolean operators. Return JSON only: {{"angles":["...","...","..."],"queries":["...","...","..."],"rationale":"..."}}. Do not answer the question itself.
Question: {query}"""


@dataclass
class Plan:
    angles: list[str]
    queries: list[str]  # keywords for scholarly databases
    rationale: str
    provider: str


async def plan(llm: LLMClient, query: str) -> Plan:
    text, provider = await llm.complete(PROMPT.format(query=query), stage="planner")
    result = parse_json_object(text) or {}
    angles = as_text_list(result.get("angles"))[:3]
    if angles:
        rationale = as_text(result.get("rationale"))
    else:
        rationale = "No usable plan was returned, so the pipeline searches for the question as written."
    queries = as_text_list(result.get("queries"))[:3] or [" ".join(tokens(query)[:8]) or query]
    return Plan(angles, queries, rationale, provider)
