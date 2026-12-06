import json
import math
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from app.core.settings import settings
from app.ml.experiment_tracker import log_run

EVAL_SET_PATH = Path(os.getenv("RAG_EVAL_SET_PATH", "configs/rag_eval_set.json"))


@dataclass
class RetrievalEvalExample:
    question: str
    relevant_terms: list[str]
    # Ground truth. Either a source file's basename ("onc_temperature.nc") or a
    # report document's doc_id ("model-metrics"). Empty means this entry carries
    # no ground truth, so it contributes to the term metrics only.
    relevant_docs: list[str] = field(default_factory=list)


@dataclass
class RetrievalEvalRow:
    question: str
    hit_at_k: int
    term_recall: float
    matched_terms: list[str]
    returned_doc_ids: list[str]
    returned_dataset_ids: list[str]
    # doc-level ground truth
    relevant_docs: list[str] = field(default_factory=list)
    retrieved_doc_keys: list[str] = field(default_factory=list)
    doc_hit_at_k: int = 0
    recall_at_k: float = 0.0
    reciprocal_rank: float = 0.0
    ndcg_at_k: float = 0.0


def _builtin_eval_set():
    """Fallback when configs/rag_eval_set.json is absent.

    Kept so the module never depends on a file being present, but the JSON is
    the source of truth: it carries the doc-level ground truth, and this list
    deliberately does not.
    """
    pairs = [
        (
            "Which Ocean Networks Canada sensor recorded the water's temperature?",
            ["onc", "temperature"],
            ["onc_temperature.nc"],
        ),
        (
            "Which NOAA dataset holds sea surface temperature readings?",
            ["noaa", "temp"],
            ["noaa_sst.nc"],
        ),
        (
            "What variable would show whether the seawater is getting saltier?",
            ["salinity"],
            ["onc_salinity.nc"],
        ),
        (
            "Which sensor tracks how much oxygen is dissolved in the water?",
            ["oxygen"],
            ["onc_oxygen.nc"],
        ),
        (
            "Is there a file that records barometric or water pressure readings?",
            ["pressure"],
            ["noaa_pressure.nc"],
        ),
        ("Which file has wind speed measurements?", ["wind"], ["noaa_wind.nc"]),
        (
            "How accurate is the trained temperature forecasting model?",
            ["rmse", "r2"],
            ["model-metrics"],
        ),
        (
            "What hyperparameters did the Optuna search settle on for the tuned model?",
            ["best_params"],
            ["hyperparameter-search"],
        ),
        (
            "Does forecasting skill for ocean water temperature change at longer time horizons?",
            ["horizon_seconds"],
            ["horizon-experiment"],
        ),
        (
            "Is air temperature more predictable than water temperature at longer horizons?",
            ["horizon_minutes"],
            ["air-temperature-benchmark"],
        ),
    ]
    return [RetrievalEvalExample(q, t, d) for q, t, d in pairs]


def load_eval_set(path=None):
    path = Path(path or EVAL_SET_PATH)
    if not path.exists():
        return _builtin_eval_set(), None
    payload = json.loads(path.read_text(encoding="utf-8"))
    examples = [
        RetrievalEvalExample(
            question=q["question"],
            relevant_terms=list(q.get("relevant_terms") or []),
            relevant_docs=list(q.get("relevant_docs") or []),
        )
        for q in payload.get("queries", [])
    ]
    return (examples or _builtin_eval_set()), payload.get("top_k")


def default_eval_set():
    return load_eval_set()[0]


def _normalize(text):
    return " ".join((text or "").lower().split())


def _term_matches(term, text):
    """Does `term` occur in `text` as the start of a word?

    This used to be a bare `term in text` substring test, which matched inside
    words and silently inflated both metrics: "onc" (meaning Ocean Networks
    Canada) also matches "concentration", and "temp" also matches "template".
    Anchoring to a word boundary keeps the eval set's intent -- "temp" is still
    meant to find "temperature", and "r2" to find "r2_score" -- while dropping
    the mid-word matches that were never relevance.
    """
    return re.search(r"\b" + re.escape(_normalize(term)), text) is not None


def _doc_keys(row):
    """Every identifier a retrieved row can be matched on.

    A manifest document's doc_id is the file's sha256, which changes whenever
    the NetCDF is re-downloaded, so the eval set keys on the basename instead.
    A report document has a stable doc_id and is keyed on that.
    """
    keys = set()
    doc_id = row.get("doc_id")
    if doc_id:
        keys.add(str(doc_id))
    src = row.get("source_file")
    if src:
        keys.add(os.path.basename(str(src).replace("\\", "/")))
    return keys


def _readable_key(keys):
    """The most human-legible identifier for a document.

    A manifest document carries two keys: a 64-char sha256 doc_id and the
    source file's basename. Reporting the sha256 makes the per-query rows
    unreadable, so prefer a filename, then any non-hex key, then whatever is
    left.
    """
    if not keys:
        return ""
    named = [k for k in keys if "." in k]
    if named:
        return sorted(named)[0]
    non_hex = [k for k in keys if not re.fullmatch(r"[0-9a-f]{32,}", k or "")]
    return sorted(non_hex or keys)[0]


def _ranked_doc_keys(results):
    """Retrieved rows collapsed to an ordered list of distinct documents.

    chunk_text splits a document into several chunks, so top_k rows can be two
    chunks of one document. Doc-level recall and nDCG have to count that as one
    document, not two.
    """
    ordered = []
    seen: set[str] = set()
    for row in results:
        keys = frozenset(_doc_keys(row))
        if not keys or keys & seen:
            continue
        seen |= set(keys)
        ordered.append(keys)
    return ordered


def _ndcg(ranked, relevant):
    """Binary-relevance nDCG over the retrieved document ranking."""
    if not relevant:
        return 0.0
    dcg = sum(1.0 / math.log2(i + 2) for i, keys in enumerate(ranked) if keys & relevant)
    ideal = sum(
        1.0 / math.log2(i + 2) for i in range(min(len(relevant), len(ranked) or len(relevant)))
    )
    return (dcg / ideal) if ideal else 0.0


def evaluate_retriever(retriever, examples=None, top_k=None):
    examples = examples or default_eval_set()
    top_k = top_k or settings.rag_eval_top_k
    rows: list[RetrievalEvalRow] = []
    for example in examples:
        results = retriever.retrieve(example.question, top_k=top_k)
        matched_terms = set()
        returned_doc_ids = []
        returned_dataset_ids = []
        hit_at_k = 0
        for row in results:
            text = _normalize(row.get("text", ""))
            returned_doc_ids.append(str(row.get("doc_id", "")))
            returned_dataset_ids.append(str(row.get("dataset_id", "")))
            row_matched = False
            for term in example.relevant_terms:
                if _term_matches(term, text):
                    matched_terms.add(term)
                    row_matched = True

            if row_matched:
                hit_at_k = 1

        recall = 0.0
        if example.relevant_terms:
            recall = len(matched_terms) / len(set(example.relevant_terms))

        # -- doc-level ground truth -------------------------------------
        relevant = {_normalize(d) for d in example.relevant_docs if d}
        ranked = [frozenset(_normalize(k) for k in keys) for keys in _ranked_doc_keys(results)]
        found = [i for i, keys in enumerate(ranked) if keys & relevant]
        doc_hit = 1 if found else 0
        doc_recall = (
            (len({k for i in found for k in ranked[i] if k in relevant}) / len(relevant))
            if relevant
            else 0.0
        )
        rr = (1.0 / (found[0] + 1)) if found else 0.0

        rows.append(
            RetrievalEvalRow(
                question=example.question,
                hit_at_k=hit_at_k,
                term_recall=recall,
                matched_terms=sorted(matched_terms),
                returned_doc_ids=returned_doc_ids,
                returned_dataset_ids=returned_dataset_ids,
                relevant_docs=sorted(relevant),
                retrieved_doc_keys=[_readable_key(k) for k in ranked],
                doc_hit_at_k=doc_hit,
                recall_at_k=doc_recall,
                reciprocal_rank=rr,
                ndcg_at_k=_ndcg(ranked, relevant),
            )
        )

    n = max(len(rows), 1)
    # No `or None` here: an empty list is already falsy, so collapsing it to
    # None changed nothing at runtime while making `graded` Optional, which
    # meant every use below had to be read as a possible None dereference.
    graded = [r for r in rows if r.relevant_docs]
    g = len(graded)

    metrics = {
        # Legacy lexical metrics. Reported first because the published figures
        # use them; they measure whether the retrieved text mentions the thing
        # asked about, which a keyword baseline also satisfies.
        "hit_at_k": sum(r.hit_at_k for r in rows) / n,
        "term_recall": sum(r.term_recall for r in rows) / n,
    }
    if g:
        metrics.update(
            {
                "doc_hit_at_k": sum(r.doc_hit_at_k for r in graded) / g,
                "recall_at_k": sum(r.recall_at_k for r in graded) / g,
                "mrr": sum(r.reciprocal_rank for r in graded) / g,
                "ndcg_at_k": sum(r.ndcg_at_k for r in graded) / g,
            }
        )

    return {
        "num_queries": len(rows),
        "num_graded_queries": g,
        "top_k": top_k,
        "metrics": metrics,
        "rows": [asdict(r) for r in rows],
    }


def save_retrieval_eval(summary):
    settings.ensure_dirs()
    summary_copy = dict(summary)
    rows = summary_copy.pop("rows", [])
    settings.rag_eval_report_path.write_text(json.dumps(summary_copy, indent=2), encoding="utf-8")
    with settings.rag_eval_rows_path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")

    log_run(
        run_name="retrieval_eval",
        params={"top_k": summary.get("top_k"), "num_queries": summary.get("num_queries")},
        metrics=summary.get("metrics", {}),
        experiment_name=settings.mlflow_rag_experiment_name,
    )

    return {
        "summary_path": str(settings.rag_eval_report_path),
        "rows_path": str(settings.rag_eval_rows_path),
    }
