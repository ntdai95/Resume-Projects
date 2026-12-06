import numpy as np
import pytest

# faiss ships a compiled extension built against a specific numpy ABI, so it
# can be unimportable in an environment that is otherwise fine. Skipping keeps
# that from masquerading as a failure of this project's code.
faiss = pytest.importorskip("faiss")

from app.retrieval.vector_store_faiss import FaissStore  # noqa: E402


def unit(vec):
    arr = np.asarray(vec, dtype="float32")
    return arr / np.linalg.norm(arr)


def test_search_ranks_the_nearer_vector_first():
    store = FaissStore(dim=3)
    store.add(
        np.vstack([unit([1, 0, 0]), unit([0, 1, 0])]),
        [{"text": "east"}, {"text": "north"}],
    )

    hits = store.search(np.vstack([unit([0.9, 0.1, 0])]), top_k=2)

    assert [h["metadata"]["text"] for h in hits] == ["east", "north"]
    assert hits[0]["score"] > hits[1]["score"]


def test_search_respects_top_k():
    store = FaissStore(dim=3)
    store.add(
        np.vstack([unit([1, 0, 0]), unit([0, 1, 0]), unit([0, 0, 1])]),
        [{"text": "a"}, {"text": "b"}, {"text": "c"}],
    )

    assert len(store.search(np.vstack([unit([1, 0, 0])]), top_k=2)) == 2


def test_metadata_is_returned_alongside_the_score():
    store = FaissStore(dim=3)
    store.add(np.vstack([unit([1, 0, 0])]), [{"doc_id": "d1", "text": "only"}])

    hit = store.search(np.vstack([unit([1, 0, 0])]), top_k=1)[0]

    assert hit["metadata"]["doc_id"] == "d1"
    assert hit["score"] == pytest.approx(1.0, abs=1e-5)


def test_save_writes_both_files(tmp_path):
    store = FaissStore(dim=3)
    store.add(np.vstack([unit([1, 0, 0])]), [{"text": "a"}])

    index_path = tmp_path / "nested" / "index.faiss"
    meta_path = tmp_path / "nested" / "meta.pkl"
    store.save(index_path, meta_path)

    assert index_path.exists()
    assert meta_path.exists()
