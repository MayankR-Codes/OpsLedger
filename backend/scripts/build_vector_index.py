"""Build and verify a self-contained Chroma + MiniLM deployment artifact."""

from datetime import date
from app.config import ROOT_DIR
from app.policies.retrieval import load_passages
from app.policies.vector_index import (build_index, ChromaVectorIndex, DIMENSION, MODEL_ID,
                                       index_path, load_embedding_model)


def main() -> int:
    try:
        passages = load_passages(ROOT_DIR / "knowledge")
        # Even when Chroma is reused, the model must exist in the build output.
        load_embedding_model(False)
        collection, count, reused = build_index(passages)
        # Verify a fresh local-only load of the saved model, not the downloaded
        # in-memory instance or a Hugging Face home-directory cache.
        load_embedding_model.cache_clear()
        hits = ChromaVectorIndex(passages).search("Enterprise restocking fee", date.max, 5)
        if not hits:
            raise RuntimeError("Bundled model verification returned no policy hits.")
        print(f"Chroma collection: {collection}")
        print(f"Embedding model: {MODEL_ID}; dimensions: {DIMENSION}")
        print(f"Passages stored: {count}; reused existing index: {reused}")
        print("Local-only bundled model and semantic query verified.")
        print(f"Local index directory: {index_path()}")
        return 0
    except Exception as exc:
        print(f"Vector index build failed ({type(exc).__name__}). Install pinned dependencies and ensure model download/cache is available.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
