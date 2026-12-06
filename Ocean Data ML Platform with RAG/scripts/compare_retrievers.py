"""Score several embedding models on the same retrieval eval set.

The pipeline is already parameterised by model name -- Embedder(model_name),
build_index(docs, model_name), Retriever(store, model_name) -- so comparing
retrievers is a loop, not a rewrite. One number from one model says nothing
about whether the choice of model mattered; a table does.

    python -m scripts.compare_retrievers
    python -m scripts.compare_retrievers --models sentence-transformers/all-MiniLM-L6-v2 BAAI/bge-small-en-v1.5
    python -m scripts.compare_retrievers --top-k 2 --out artifacts/reports/retriever_comparison.json

Reports both metric families side by side on purpose. The lexical pair
(hit_at_k, term_recall) only asks whether the retrieved text mentions the thing
asked about, which a keyword matcher satisfies by construction; the doc-level
pair (recall_at_k, mrr, ndcg_at_k) is scored against ground-truth document ids.
Where the two families rank the models differently, the lexical one is the
weaker evidence.
"""

import argparse
import json
from pathlib import Path

from app.core.settings import settings
from app.rag.evaluation import evaluate_retriever, load_eval_set
from app.rag.runtime import load_docs
from app.retrieval.index_builder import build_index
from app.retrieval.retriever import Retriever

DEFAULT_MODELS = [
    "sentence-transformers/all-MiniLM-L6-v2",
    "sentence-transformers/all-MiniLM-L12-v2",
    "sentence-transformers/paraphrase-MiniLM-L6-v2",
    "sentence-transformers/multi-qa-MiniLM-L6-cos-v1",
]

COLUMNS = ["hit_at_k", "term_recall", "doc_hit_at_k", "recall_at_k", "mrr", "ndcg_at_k"]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    ap.add_argument("--top-k", type=int, default=None)
    ap.add_argument("--out", default="artifacts/reports/retriever_comparison.json")
    args = ap.parse_args()

    settings.ensure_dirs()
    docs = load_docs()
    if not docs:
        raise RuntimeError("No documents found. Run extract_manifest first.")

    examples, set_top_k = load_eval_set()
    top_k = args.top_k or set_top_k or settings.rag_eval_top_k

    results = []
    for name in args.models:
        try:
            store = build_index(docs, name)
            retriever = Retriever(store, name)
            summary = evaluate_retriever(retriever, examples=examples, top_k=top_k)
            results.append(
                {
                    "model": name,
                    "metrics": summary["metrics"],
                    "num_queries": summary["num_queries"],
                    "num_graded_queries": summary["num_graded_queries"],
                }
            )
            print("  scored %s" % name)
        except Exception as exc:  # noqa: BLE001
            # A model that cannot be downloaded or loaded is recorded rather
            # than allowed to abort the sweep, so one bad name does not cost
            # every other model's run.
            results.append({"model": name, "error": "%s: %s" % (type(exc).__name__, exc)})
            print("  FAILED %s -> %s" % (name, type(exc).__name__))

    payload = {
        "top_k": top_k,
        "corpus_docs": len(docs),
        "eval_queries": len(examples),
        "results": results,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    width = max(len(r["model"]) for r in results)
    print()
    print("%-*s  %s" % (width, "model", "  ".join("%-11s" % c for c in COLUMNS)))
    for r in results:
        if "error" in r:
            print("%-*s  %s" % (width, r["model"], r["error"][:60]))
            continue
        cells = "  ".join(
            "%-11s" % ("%.4f" % r["metrics"][c] if c in r["metrics"] else "-") for c in COLUMNS
        )
        print("%-*s  %s" % (width, r["model"], cells))
    print()
    print("wrote %s" % out)


if __name__ == "__main__":
    main()
