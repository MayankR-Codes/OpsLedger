"""Build ChromaDB policy embeddings: python -m scripts.build_vector_index."""

from app.config import ROOT_DIR
from app.policies.retrieval import load_passages
from app.policies.vector_index import build_index, DIMENSION, MODEL_ID, index_path


def main() -> int:
    try:
        passages = load_passages(ROOT_DIR / "knowledge")
        collection, count, reused = build_index(passages)
        print(f"Chroma collection: {collection}")
        print(f"Embedding model: {MODEL_ID}; dimensions: {DIMENSION}")
        print(f"Passages stored: {count}; reused existing index: {reused}")
        print(f"Local index directory: {index_path()}")
        return 0
    except Exception as exc:
        print(f"Vector index build failed ({type(exc).__name__}). Install pinned dependencies and ensure model download/cache is available.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
