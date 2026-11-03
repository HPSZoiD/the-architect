"""Embedding models for note indexing and retrieval (P4-T2)."""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from typing import Any

import numpy as np

from architect.core.logging_setup import get_logger

logger = get_logger("memory.embeddings")


class BaseEmbedder(ABC):
    """Abstract interface for text embedding providers."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Embedding dimension size."""
        ...

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> np.ndarray:
        """Embed a list of text passages. Returns 2D float32 array of shape (N, dim)."""
        ...

    def embed_query(self, query: str) -> np.ndarray:
        """Embed a single query string. Returns 1D float32 array of shape (dim,)."""
        res = self.embed_texts([query])
        return res[0]


class LocalTransformerEmbedder(BaseEmbedder):
    """Local embedding using HuggingFace / Transformers models with mean pooling."""

    def __init__(
        self,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
        *,
        device: str = "cpu",
    ) -> None:
        self.model_name = model_name
        self.device = device
        self._tokenizer: Any = None
        self._model: Any = None
        self._dimension: int = 384

    def _ensure_loaded(self) -> None:
        if self._model is not None and self._tokenizer is not None:
            return

        from transformers import AutoModel, AutoTokenizer

        logger.info(f"Loading local embedding model '{self.model_name}' on {self.device}...")
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_name)
        self._model = AutoModel.from_pretrained(self.model_name).to(self.device)
        self._model.eval()
        self._dimension = int(self._model.config.hidden_size)

    @property
    def dimension(self) -> int:
        self._ensure_loaded()
        return self._dimension

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, self.dimension), dtype=np.float32)

        self._ensure_loaded()
        import torch

        # Batch encode with padding and truncation
        encoded = self._tokenizer(
            texts,
            padding=True,
            truncation=True,
            max_length=512,
            return_tensors="pt",
        ).to(self.device)

        with torch.no_grad():
            outputs = self._model(**encoded)
            attention_mask = encoded["attention_mask"].unsqueeze(-1)
            token_embeddings = outputs.last_hidden_state

            # Mean pooling considering attention mask
            input_mask_expanded = attention_mask.expand(token_embeddings.size()).float()
            sum_embeddings = torch.sum(token_embeddings * input_mask_expanded, 1)
            sum_mask = torch.clamp(input_mask_expanded.sum(1), min=1e-9)
            mean_pooled = sum_embeddings / sum_mask

            # L2 normalization for cosine similarity via dot product
            normalized = torch.nn.functional.normalize(mean_pooled, p=2, dim=1)
            return normalized.cpu().numpy().astype(np.float32)


class MockEmbedder(BaseEmbedder):
    """Deterministic, zero-dependency embedder for unit tests and offline testing."""

    def __init__(self, dimension: int = 64) -> None:
        self._dim = dimension

    @property
    def dimension(self) -> int:
        return self._dim

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, self._dim), dtype=np.float32)

        vectors: list[np.ndarray] = []
        for text in texts:
            vec = np.zeros(self._dim, dtype=np.float32)
            clean = text.lower().strip()
            if not clean:
                vectors.append(vec)
                continue

            words = clean.split()
            for word in words:
                h = int(hashlib.md5(word.encode("utf-8")).hexdigest(), 16)
                idx = h % self._dim
                sign = 1.0 if ((h >> 4) % 2 == 0) else -1.0
                vec[idx] += sign

            norm = np.linalg.norm(vec)
            if norm > 1e-6:
                vec = vec / norm
            vectors.append(vec)

        return np.vstack(vectors).astype(np.float32)

