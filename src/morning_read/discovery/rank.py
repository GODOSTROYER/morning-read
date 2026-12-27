"""Local title and duty search. Only the index builder needs the model files."""

import re
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

Vector = NDArray[np.float32]
_METHODS = ("bm25", "semantic", "hybrid")
_WORD = re.compile(r"[^\W_]+(?:\+\+|#)?")
_STOP = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "by",
    "for",
    "from",
    "in",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
}


@dataclass(frozen=True)
class Hit:
    source: str
    title: str
    duties: str
    requirement: str
    lexical_rank: int | None
    semantic_rank: int | None


def _terms(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) <= 64]


def _embedder(folder: Path) -> Callable[[str], Vector]:
    try:
        from safetensors.numpy import load_file
        from tokenizers import Tokenizer
    except ImportError as exc:
        raise RuntimeError("Install tokenizers and safetensors to build the search index.") from exc

    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    weights: Vector = load_file(str(folder / "model.safetensors"))["embeddings"]
    unknown = tokenizer.token_to_id("[UNK]")

    def embed(word: str) -> Vector:
        ids = tokenizer.encode(word, add_special_tokens=False).ids
        if not ids or unknown in ids:
            return np.zeros(weights.shape[1], dtype=np.float32)
        result: Vector = weights[ids].mean(axis=0)
        return result

    return embed


def build_index(folder: Path, rows: Iterable[tuple[str, str, str, str]], target: Path) -> None:
    """Stream rows into a fresh database. Row IDs break ties in input order."""
    embed = _embedder(folder)
    vocabulary: dict[str, Vector] = {}
    zero = np.zeros_like(embed(""))
    with closing(sqlite3.connect(target)) as db, db:
        db.execute("BEGIN")
        db.execute("""CREATE VIRTUAL TABLE jobs USING fts5(
            source UNINDEXED, title, duties, requirement UNINDEXED, vector UNINDEXED,
            tokenize="unicode61 tokenchars '+#'")""")
        db.execute("CREATE TABLE words(term TEXT PRIMARY KEY, vector BLOB) WITHOUT ROWID")
        for source, title, duties, requirement in rows:
            terms = _terms(f"{title} {duties}")
            for word in terms:
                if word not in vocabulary:
                    vocabulary[word] = embed(word)
            vector = np.mean([vocabulary[w] for w in terms], axis=0) if terms else zero
            length = np.linalg.norm(vector)
            if length:
                vector /= length
            db.execute(
                "INSERT INTO jobs VALUES (?, ?, ?, ?, ?)",
                (source, title, duties, requirement, vector.astype("<f4").tobytes()),
            )
        db.executemany(
            "INSERT INTO words VALUES (?, ?)",
            ((word, vec.astype("<f4").tobytes()) for word, vec in vocabulary.items()),
        )


class Index:
    """Keep the corpus matrix in memory and open a read-only connection per search."""

    def __init__(self, target: Path) -> None:
        self._path = target.resolve()
        self._uri = self._path.as_uri() + "?mode=ro"
        self._version = self._file_version()
        with closing(sqlite3.connect(self._uri, uri=True)) as db:
            rows = db.execute("SELECT source, vector FROM jobs ORDER BY rowid").fetchall()
        sources = [s for s, _ in rows]
        self.counts = dict(Counter(sources))
        # Compare source names as Python strings. NumPy strings lose trailing nulls.
        self._names = tuple(self.counts)
        ids = {name: i for i, name in enumerate(self._names)}
        self._sources = np.fromiter((ids[s] for s in sources), dtype=np.intp)
        data = b"".join(v for _, v in rows)
        self._vectors = np.frombuffer(data, dtype="<f4").reshape(len(rows), -1 if rows else 0)

    def _file_version(self) -> tuple[int, int, int, int]:
        stat = self._path.stat()
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns

    def search(
        self, text: str, method: str, sources: tuple[str, ...], limit: int = 20
    ) -> list[Hit]:
        if method not in _METHODS:
            raise ValueError(f"Unknown search method: {method}")
        return self._search(text, (method,), sources, limit)[method]

    def compare(self, text: str, sources: tuple[str, ...], limit: int = 20) -> dict[str, list[Hit]]:
        """Return all three searches using the same two component rankings."""
        return self._search(text, _METHODS, sources, limit)

    def _search(
        self, text: str, methods: tuple[str, ...], sources: tuple[str, ...], limit: int
    ) -> dict[str, list[Hit]]:
        results: dict[str, list[Hit]] = {method: [] for method in methods}
        terms = list(dict.fromkeys(_terms(text[:8192])))[:64]
        selected = np.array([s in sources for s in self._names], dtype=bool)
        if not terms or not selected.any() or limit <= 0:
            return results
        with closing(sqlite3.connect(self._uri, uri=True)) as db:
            # The builder atomically replaces the file. Cached row IDs then belong
            # to the old corpus and can no longer safely filter this connection.
            if self._file_version() != self._version:
                raise RuntimeError("Search index changed, reopen it before searching.")
            params = ",".join("?" for _ in terms)
            words = db.execute(
                f"SELECT term, vector FROM words WHERE term IN ({params}) ORDER BY term", terms
            ).fetchall()
            if not words:
                return results
            # Only literal, normalized corpus terms enter MATCH, never raw query syntax.
            match = " OR ".join(f'"{word}"' for word, _ in words)
            matches = db.execute(
                "SELECT rowid FROM jobs WHERE jobs MATCH ? ORDER BY rank, rowid", (match,)
            )
            lexical = np.fromiter((i - 1 for (i,) in matches), dtype=np.intp)
            allowed = selected[self._sources]
            lexical = lexical[allowed[lexical]]

            query = np.frombuffer(b"".join(v for _, v in words), dtype="<f4")
            # Unit document vectors make a dot product equivalent to cosine for ordering.
            scores = self._vectors @ query.reshape(len(words), -1).mean(axis=0)
            semantic = np.flatnonzero(allowed & (scores > 0))
            semantic = semantic[np.argsort(-scores[semantic], kind="stable")]

            ranks = np.zeros((2, len(scores)), dtype=np.int32)
            ranks[0, lexical] = np.arange(1, len(lexical) + 1)
            ranks[1, semantic] = np.arange(1, len(semantic) + 1)
            orders = {"bm25": lexical, "semantic": semantic}
            if "hybrid" in methods:
                fusion = np.where(ranks, 1.0 / (60 + ranks), 0.0).sum(axis=0)
                # Keep all ties at the boundary in input order before the stable sort.
                cutoff = np.partition(fusion, -limit)[-limit] if limit < len(fusion) else 0
                order = np.flatnonzero((fusion > 0) & (fusion >= cutoff))
                orders["hybrid"] = order[np.argsort(-fusion[order], kind="stable")]

            hits: dict[int, Hit] = {}
            for method in methods:
                for i in orders[method][:limit].tolist():
                    if i not in hits:
                        source, title, duties, requirement = db.execute(
                            "SELECT source, title, duties, requirement FROM jobs WHERE rowid = ?",
                            (i + 1,),
                        ).fetchone()
                        lex, sem = ranks[:, i]
                        hits[i] = Hit(
                            source, title, duties, requirement, int(lex) or None, int(sem) or None
                        )
                    results[method].append(hits[i])
            return results
