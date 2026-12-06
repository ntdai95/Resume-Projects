import numpy as np
import pytest

from app.retrieval import index_builder, retriever


class FakeEmbedder:
    def __init__(self, model_name):
        self.model_name = model_name

    def encode(self, texts):
        # One deterministic 4-dim vector per text, no model download.
        return np.asarray([[float(len(t)), 1.0, 0.0, 0.0] for t in texts], dtype="float32")


class FakeStore:
    def __init__(self, dim):
        self.dim = dim
        self.embeddings = None
        self.metadata = []
        self.last_top_k = None

    def add(self, embeddings, metadata):
        self.embeddings = embeddings
        self.metadata = list(metadata)

    def search(self, query_embedding, top_k=5):
        self.last_top_k = top_k
        return [{"score": 0.62, "metadata": m} for m in self.metadata[:top_k]]


def test_retriever_flattens_store_rows(monkeypatch):
    monkeypatch.setattr(retriever, "Embedder", FakeEmbedder)
    store = FakeStore(dim=4)
    store.metadata = [
        {
            "doc_id": "sha256abc",
            "dataset_id": "onc",
            "source_file": "onc_oxygen.nc",
            "variable": "oxygen_corrected",
            "chunk_id": "sha256abc:0",
            "text": "Dataset onc measuring oxygen_corrected.",
        }
    ]

    hit = retriever.Retriever(store, "any-model").retrieve("which sensor measured oxygen?")[0]

    assert hit["score"] == 0.62
    assert hit["doc_id"] == "sha256abc"
    assert hit["source_file"] == "onc_oxygen.nc"
    assert hit["chunk_id"] == "sha256abc:0"
    assert "oxygen_corrected" in hit["text"]


def test_retriever_survives_rows_with_no_metadata(monkeypatch):
    monkeypatch.setattr(retriever, "Embedder", FakeEmbedder)

    class NullMetadataStore(FakeStore):
        def search(self, query_embedding, top_k=5):
            return [{"score": 0.1, "metadata": None}, {"score": 0.2}]

    hits = retriever.Retriever(NullMetadataStore(dim=4), "any-model").retrieve("q")

    assert len(hits) == 2
    assert all(h["doc_id"] is None for h in hits)
    assert all(h["text"] == "" for h in hits)


def test_retriever_passes_top_k_to_the_store(monkeypatch):
    monkeypatch.setattr(retriever, "Embedder", FakeEmbedder)
    store = FakeStore(dim=4)

    retriever.Retriever(store, "any-model").retrieve("q", top_k=3)

    assert store.last_top_k == 3


def test_build_index_chunks_documents_and_tags_each_chunk(monkeypatch):
    monkeypatch.setattr("app.retrieval.embedder.Embedder", FakeEmbedder)
    monkeypatch.setattr(index_builder, "store_class", lambda: FakeStore)

    docs = [{"doc_id": "d1", "text": "a" * 1500}, {"doc_id": "d2", "text": "short"}]
    store = index_builder.build_index(docs, "any-model")

    # 1500 characters at the default window produces three chunks, plus one
    # for the short document.
    assert len(store.metadata) == 4
    assert [m["chunk_id"] for m in store.metadata][:3] == ["d1:0", "d1:1", "d1:2"]
    assert store.metadata[-1]["chunk_id"] == "d2:0"
    # The chunk's own text replaces the document's, otherwise every chunk
    # would carry the whole document and the retrieved span would be wrong.
    assert store.metadata[0]["text"] != docs[0]["text"]


def test_store_class_selects_qdrant(monkeypatch):
    monkeypatch.setattr(index_builder.settings, "vector_backend", "qdrant")

    assert index_builder.store_class().__name__ == "QdrantStore"


def test_store_class_defaults_to_faiss(monkeypatch):
    # Guarded separately from the qdrant case: resolving this branch imports
    # faiss, and the point of the lazy import is that one backend can be
    # missing without breaking the other.
    pytest.importorskip("faiss")
    monkeypatch.setattr(index_builder.settings, "vector_backend", "faiss")

    assert index_builder.store_class().__name__ == "FaissStore"
