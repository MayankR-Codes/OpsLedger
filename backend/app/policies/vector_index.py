"""Persistent Chroma policy passage index using local MiniLM embeddings.

Only fictional policy text is embedded. PostgreSQL remains the authoritative
order/refund ledger. The corpus fingerprint prevents stale vectors from being
used after text/metadata edits. No model download or index build on requests.
"""

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import json
from functools import lru_cache
from pathlib import Path
from typing import Callable, TYPE_CHECKING
import math

from app.config import ROOT_DIR, get_settings

if TYPE_CHECKING:
    from app.policies.retrieval import Passage


MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
DIMENSION = 384
INDEX_VERSION = "minilm-token-window-mean-v1"
MIN_SIMILARITY = 0.35  # conservative relevance floor, not a calibrated confidence score
Encoder = Callable[[list[str]], list[list[float]]]


class VectorIndexUnavailable(RuntimeError):
    """The index, dependency, model cache, or vector query is unavailable."""


@dataclass(frozen=True)
class VectorHit:
    passage_id: str
    similarity: float


def corpus_fingerprint(passages: tuple["Passage", ...]) -> str:
    """Identity includes text, titles, citation IDs, dates and embedding algorithm."""
    rows = [(p.passage_id, p.source.document_id, p.source.section_id,
             p.effective_on.isoformat(), p.searchable_text) for p in passages]
    payload = json.dumps([MODEL_ID, DIMENSION, INDEX_VERSION, rows], ensure_ascii=False, separators=(",", ":"))
    return sha256(payload.encode("utf-8")).hexdigest()


def index_path() -> Path:
    path = Path(get_settings().chroma_path).expanduser()
    return path if path.is_absolute() else ROOT_DIR / path


def embedding_path() -> Path:
    """Bundle weights beside the deployed index rather than in a build user's cache."""
    return index_path() / "minilm-model"


def embedding_available() -> bool:
    target = embedding_path()
    try:
        return ((target / "opsledger-model-id.txt").read_text(encoding="utf-8") == MODEL_ID
                and (target / "modules.json").is_file()
                and (target / "config.json").is_file()
                and ((target / "model.safetensors").is_file() or (target / "pytorch_model.bin").is_file()))
    except OSError:
        return False


@lru_cache(maxsize=2)
def load_embedding_model(local_only: bool):
    """Build saves a self-contained model; runtime never searches remote or home caches."""
    bundled = embedding_available()
    if local_only and not bundled:
        # Fail fast before importing torch/transformers, which can be very slow
        # on a small hosted instance when the build artifact is absent.
        raise VectorIndexUnavailable("Bundled MiniLM model is missing; build the index.")
    from sentence_transformers import SentenceTransformer

    target = embedding_path()
    model = SentenceTransformer(str(target) if bundled else MODEL_ID, device="cpu",
                                trust_remote_code=False, local_files_only=bundled or local_only)
    if model.get_sentence_embedding_dimension() != DIMENSION:
        raise VectorIndexUnavailable("Unexpected embedding dimension.")
    if not bundled:
        # Explicit build only. Write the identity marker last so a partial save
        # cannot be mistaken for a complete deployable model directory.
        target.mkdir(parents=True, exist_ok=True)
        model.save(str(target))
        (target / "opsledger-model-id.txt").write_text(MODEL_ID, encoding="utf-8")
    return model


def encode_texts(texts: list[str], *, local_only: bool = True) -> list[list[float]]:
    """One normalized 384-dimensional embedding per original passage/query.

    MiniLM has a 256-wordpiece limit. For longer text, split token windows
    (rather than silently truncating), encode windows, and take a normalized
    token-weighted mean. This preserves each current canonical passage identity as the corpus grows.
    """
    import numpy as np

    model = load_embedding_model(local_only)
    tokenizer = model.tokenizer
    max_tokens = model.max_seq_length - tokenizer.num_special_tokens_to_add(pair=False)
    if max_tokens < 8:
        raise VectorIndexUnavailable("Embedding model token limit is invalid.")
    windows: list[str] = []
    groups: list[tuple[int, list[int]]] = []
    for text in texts:
        token_ids = tokenizer(text, add_special_tokens=False, truncation=False, verbose=False)["input_ids"]
        # Empty strings are not valid evidence/query inputs for the index.
        if not token_ids:
            raise VectorIndexUnavailable("Cannot embed empty text.")
        start = len(windows)
        lengths: list[int] = []
        if len(token_ids) <= max_tokens:
            windows.append(text)
            lengths.append(len(token_ids))
        else:
            for offset in range(0, len(token_ids), max_tokens):
                segment = token_ids[offset:offset + max_tokens]
                windows.append(tokenizer.decode(segment, skip_special_tokens=True, clean_up_tokenization_spaces=False))
                lengths.append(len(segment))
        groups.append((start, lengths))
    vectors = model.encode(windows, batch_size=16, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
    output = []
    for start, weights in groups:
        combined = np.average(vectors[start:start + len(weights)], axis=0, weights=weights)
        norm = float(np.linalg.norm(combined))
        if not math.isfinite(norm) or norm <= 0 or combined.shape != (DIMENSION,):
            raise VectorIndexUnavailable("Invalid embedding vector.")
        output.append((combined / norm).astype(float).tolist())
    return output


def _client(path: Path):
    # Lazy import keeps keyword retrieval available without optional dependencies.
    import chromadb
    from chromadb.config import Settings

    return chromadb.PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))


def _collection_name(fingerprint: str) -> str:
    return "opsledger_policy_" + fingerprint[:24]


def _metadata(fingerprint: str) -> dict:
    return {"corpus_fingerprint": fingerprint, "embedding_model": MODEL_ID,
            "dimension": DIMENSION, "index_version": INDEX_VERSION}


def _verify_collection(collection, passages: tuple["Passage", ...], fingerprint: str) -> None:
    expected = _metadata(fingerprint)
    actual = collection.metadata or {}
    if any(actual.get(k) != v for k, v in expected.items()):
        raise VectorIndexUnavailable("Chroma collection fingerprint or model does not match.")
    ids = collection.get(include=["metadatas"])["ids"]
    if set(ids) != {p.passage_id for p in passages} or collection.count() != len(passages):
        raise VectorIndexUnavailable("Chroma collection is missing or stale; build the index.")


def build_index(passages: tuple["Passage", ...], *, path: Path | None = None,
                encoder: Encoder | None = None) -> tuple[str, int, bool]:
    """Explicit, repeatable build; reused if exact corpus index already exists.

    Content-addressed collections avoid deleting existing indexes. A partial
    build never passes verification. Upsert is safe with stable passage IDs.
    """
    fingerprint = corpus_fingerprint(passages)
    client = _client(path or index_path())
    collection = client.get_or_create_collection(name=_collection_name(fingerprint),
        metadata=_metadata(fingerprint), configuration={"hnsw": {"space": "cosine"}}, embedding_function=None)
    try:
        _verify_collection(collection, passages, fingerprint)
        return collection.name, collection.count(), True
    except VectorIndexUnavailable:
        pass
    metadata = _metadata(fingerprint)
    if any((collection.metadata or {}).get(k) != v for k, v in metadata.items()):
        raise VectorIndexUnavailable("Refusing to overwrite a mismatched collection.")
    encode = encoder or (lambda texts: encode_texts(texts, local_only=False))
    vectors = encode([p.searchable_text for p in passages])
    if len(vectors) != len(passages) or any(len(v) != DIMENSION or not all(math.isfinite(x) for x in v) for v in vectors):
        raise VectorIndexUnavailable("Unexpected embedding shape or non-finite value.")
    collection.upsert(ids=[p.passage_id for p in passages], embeddings=vectors,
        documents=[p.text for p in passages], metadatas=[{
            "document_id": p.source.document_id, "section_id": p.source.section_id,
            "title": p.document_title, "subsection": p.subsection,
            "effective_on": p.effective_on.isoformat(), "effective_day": p.effective_on.toordinal(),
        } for p in passages])
    _verify_collection(collection, passages, fingerprint)
    return collection.name, collection.count(), False


class ChromaVectorIndex:
    """Read-only semantic retrieval adapter. The canonical Markdown owns citations."""

    def __init__(self, passages: tuple["Passage", ...], *, path: Path | None = None,
                 encoder: Encoder | None = None):
        target = path or index_path()
        if not target.is_dir():
            raise VectorIndexUnavailable("Chroma index has not been built.")
        if encoder is None and not embedding_available():
            raise VectorIndexUnavailable("Bundled MiniLM model is missing; build the index.")
        fingerprint = corpus_fingerprint(passages)
        self.client = _client(target)
        self.collection = self.client.get_collection(_collection_name(fingerprint), embedding_function=None)
        _verify_collection(self.collection, passages, fingerprint)
        self.encode = encoder or (lambda texts: encode_texts(texts, local_only=True))

    def search(self, question: str, as_of: date, limit: int) -> tuple[VectorHit, ...]:
        vector = self.encode([question])[0]
        if len(vector) != DIMENSION or not all(math.isfinite(x) for x in vector):
            raise VectorIndexUnavailable("Invalid query embedding.")
        # Date filtering takes place before ranking; future addenda cannot leak.
        result = self.collection.query(query_embeddings=[vector],
            n_results=min(limit, self.collection.count()),
            where={"effective_day": {"$lte": as_of.toordinal()}}, include=["distances"])
        ids = result["ids"][0]
        distances = result["distances"][0]
        # Chroma cosine distance = 1 - cosine similarity. Similarity is not confidence.
        hits = [VectorHit(pid, 1.0 - float(distance)) for pid, distance in zip(ids, distances)
                if math.isfinite(float(distance)) and 1.0 - float(distance) >= MIN_SIMILARITY]
        return tuple(sorted(hits, key=lambda hit: (-hit.similarity, hit.passage_id)))
