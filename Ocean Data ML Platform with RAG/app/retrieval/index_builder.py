from app.core.settings import settings
from app.retrieval.chunker import chunk_text
from app.retrieval.vector_store_faiss import FaissStore
from app.retrieval.vector_store_qdrant import QdrantStore


def build_index(docs, model_name):
    from app.retrieval.embedder import Embedder

    texts, meta = [], []
    for doc in docs:
        for i, chunk in enumerate(chunk_text(doc["text"])):
            texts.append(chunk)
            meta.append({**doc, "chunk_id": f'{doc["doc_id"]}:{i}', "text": chunk})

    embeddings = Embedder(model_name).encode(texts)
    # Build the backend first, then populate it, so the two stores are not
    # bound to the same name. Rebinding made the second assignment look like a
    # type error, since the name had already been inferred as QdrantStore.
    store_cls = QdrantStore if settings.vector_backend == "qdrant" else FaissStore

    store = store_cls(dim=embeddings.shape[1])
    store.add(embeddings, meta)
    return store
