from app.core.settings import settings
from app.retrieval.chunker import chunk_text


def store_class():
    """Resolve the configured backend, importing only the one in use.

    Imported here rather than at module scope so this module loads with just
    one backend installed. Both were imported up front, which meant faiss had
    to be present to run a qdrant deployment and vice versa, and an
    environment missing either could not import the indexer at all.
    """
    if settings.vector_backend == "qdrant":
        from app.retrieval.vector_store_qdrant import QdrantStore

        return QdrantStore

    from app.retrieval.vector_store_faiss import FaissStore

    return FaissStore


def build_index(docs, model_name):
    from app.retrieval.embedder import Embedder

    texts, meta = [], []
    for doc in docs:
        for i, chunk in enumerate(chunk_text(doc["text"])):
            texts.append(chunk)
            meta.append({**doc, "chunk_id": f'{doc["doc_id"]}:{i}', "text": chunk})

    embeddings = Embedder(model_name).encode(texts)
    store = store_class()(dim=embeddings.shape[1])
    store.add(embeddings, meta)
    return store
