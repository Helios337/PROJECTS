"""Passage and query embeddings. Tests use the hashing embedder."""

from __future__ import annotations

import hashlib
import re

import numpy as np

from .config import EMBED_MODEL, embedder_kind


def l2norm(matrix: np.ndarray) -> np.ndarray:
    matrix = np.asarray(matrix, dtype=np.float32)
    if matrix.ndim == 1:
        matrix = matrix.reshape(1, -1)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


class HashEmbedder:
    """Deterministic bag-of-tokens vectors. Used by tests, not by the live desk."""

    name = "hash:64"
    dim = 64

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        return self._embed(texts)

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed([text])[0]

    def _embed(self, texts: list[str]) -> np.ndarray:
        rows = np.zeros((len(texts), self.dim), dtype=np.float32)
        for index, text in enumerate(texts):
            for token in re.findall(r"[a-z0-9]+", text.lower()):
                digest = hashlib.sha256(token.encode()).digest()
                bucket = int.from_bytes(digest[:4], "little") % self.dim
                sign = 1.0 if digest[4] % 2 == 0 else -1.0
                rows[index, bucket] += sign
        return l2norm(rows)


class FastEmbedder:
    name = f"fastembed:{EMBED_MODEL}"

    def __init__(self) -> None:
        from fastembed import TextEmbedding

        self.model = TextEmbedding(model_name=EMBED_MODEL)
        probe = np.asarray(next(self.model.embed(["probe"])), dtype=np.float32)
        self.dim = int(probe.shape[0])

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        vectors = [np.asarray(vector, dtype=np.float32) for vector in self.model.embed(texts)]
        return l2norm(np.vstack(vectors))

    def embed_query(self, text: str) -> np.ndarray:
        query = getattr(self.model, "query_embed", None)
        if query is not None:
            vector = next(query([text]))
        else:
            vector = next(self.model.embed([text]))
        return l2norm(np.asarray(vector, dtype=np.float32))[0]


def make_embedder():
    if embedder_kind() == "hash":
        return HashEmbedder()
    return FastEmbedder()
