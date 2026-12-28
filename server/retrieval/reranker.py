"""Local cross-encoder reranking with a lexical fallback."""
from __future__ import annotations

import logging
import math
import threading
from pathlib import Path
from typing import Any

from .text import tokens

logger = logging.getLogger(__name__)
CROSS_ENCODER = "local DistilBERT CrossEncoder"
LEXICAL = "lexical fallback"
MAX_LENGTH = 256  # the checkpoint's training length


class Reranker:
    """Loads lazily: importing torch and the checkpoint can take most of a minute."""

    def __init__(self, model_dir: Path, enabled: bool = True) -> None:
        self._model_dir = model_dir
        self._lock = threading.Lock()
        self._loaded = not enabled
        self._model: Any = None
        self._tokenizer: Any = None

    @property
    def mode(self) -> str:
        if not self._loaded:
            return "loading"
        return CROSS_ENCODER if self._model is not None else LEXICAL

    def load(self) -> None:
        """Load the checkpoint once; concurrent callers wait for the first."""
        with self._lock:
            if self._loaded:
                return
            try:
                from transformers import AutoModelForSequenceClassification, AutoTokenizer

                tokenizer = AutoTokenizer.from_pretrained(str(self._model_dir), local_files_only=True)
                model = AutoModelForSequenceClassification.from_pretrained(str(self._model_dir), local_files_only=True)
                self._tokenizer, self._model = tokenizer, model.eval()
            except Exception as exc:
                logger.warning("CrossEncoder unavailable, using lexical fallback: %s", exc)
            self._loaded = True

    def score(self, query: str, passages: list[str]) -> tuple[list[float], str]:
        """Return one 0..1 score per passage and the scoring mode actually used."""
        if not passages:
            return [], self.mode
        self.load()
        if self._model is not None:
            try:
                return self._cross_encode(query, passages), CROSS_ENCODER
            except Exception as exc:
                logger.warning("CrossEncoder inference failed, using lexical fallback: %s", exc)
        return self._lexical(query, passages), LEXICAL

    def _cross_encode(self, query: str, passages: list[str]) -> list[float]:
        import torch

        encoded = self._tokenizer(
            [query] * len(passages), passages, padding=True, truncation=True, max_length=MAX_LENGTH, return_tensors="pt"
        )
        with torch.no_grad():
            logits = self._model(**encoded).logits.reshape(-1).tolist()
        # The model emits raw logits, so always apply the sigmoid. Applying it
        # only when a batch looked out of range made scores incomparable.
        return [1 / (1 + math.exp(-logit)) for logit in logits]

    @staticmethod
    def _lexical(query: str, passages: list[str]) -> list[float]:
        terms = set(tokens(query))
        return [len(terms & set(tokens(passage))) / max(len(terms), 1) for passage in passages]
