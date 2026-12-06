# Retrieval evaluation in detail

Why the two metric families disagree and whether the embedding model
matters on this corpus. Summarised in the
[RAG retrieval section of the README](../README.md#rag-retrieval).

### The two metric families disagree, and the weaker one flatters

The first two rows are lexical: they ask whether the retrieved passage
mentions the thing asked about. The last four score against the
ground-truth document for each query, held in `configs/rag_eval_set.json`
(one document per query, so every document is the answer to exactly one
question).

They disagree on one query, and it is worth reading closely:

> *"Which NOAA dataset holds sea surface temperature readings?"*
> Retrieved: `onc_temperature.nc`, `onc_salinity.nc`

Both results are from the wrong provider. Not one NOAA document came back,
and the question names NOAA explicitly. The lexical metric scores this a
**hit**, because `"temp"` matches *Temperature* in the ONC file. The
ground-truth metric scores it **0**, which is what actually happened.

That is the whole case against reporting a keyword-overlap proxy on its
own: it rewarded a complete retrieval failure because the wrong document
happened to contain the right word. A keyword baseline would score well on
it by construction, which also means it cannot measure the thing a dense
retriever is for. The doc-level numbers are the ones to compare retrievers
on, and `scripts/compare_retrievers.py` reports both families side by side
so a disagreement stays visible rather than being averaged away.

MRR of 0.7 against doc hit@k of 0.8 says something further: when the right
document is retrieved it is not always ranked first. Two queries put it at
rank 2: the ONC water-temperature question returns salinity above
temperature, and the air-temperature question returns the ocean horizon
experiment above the air one.

The remaining genuine miss is a legible failure, not noise: asked whether
ocean water temperature's forecast skill changes at longer horizons, the
retriever returned the model-metrics document instead of the
horizon-experiment one, a reasonable confusion between two documents that
are both, in a shallow sense, "about the model." Full per-query results,
including the ranked document ids, are in
`artifacts/reports/rag_eval_rows.jsonl`.

### Does the choice of embedding model matter here

`scripts/compare_retrievers.py` scores the same queries against four
sentence-transformers models. The pipeline was already parameterised by
model name, so this is a loop rather than a rewrite.

| Model | hit@k | term recall | doc hit@k | recall@k | MRR | nDCG@k |
|---|---|---|---|---|---|---|
| `all-MiniLM-L6-v2` (default) | 0.900 | 0.850 | 0.800 | 0.800 | 0.700 | 0.726 |
| `all-MiniLM-L12-v2` | 0.900 | 0.850 | 0.800 | 0.800 | 0.700 | 0.726 |
| `paraphrase-MiniLM-L6-v2` | 0.700 | 0.700 | 0.600 | 0.600 | 0.550 | 0.563 |
| `multi-qa-MiniLM-L6-cos-v1` | 1.000 | 0.950 | **0.900** | 0.900 | **0.750** | **0.789** |

Three things fall out of this.

The model choice matters more than the retriever architecture does at this
scale: doc hit@k spans 0.6 to 0.9 across four models of nearly identical
size. `multi-qa-MiniLM-L6-cos-v1` wins on every metric, which is what its
training objective predicts, since it is trained for question-to-passage
retrieval and that is literally this task. `paraphrase-MiniLM-L6-v2` is
the worst, also as predicted: paraphrase similarity is the wrong objective
for asymmetric question-document matching. Doubling the layers from L6 to
L12 changed nothing at all.

**The two metric families rank all four models identically here.** That is
worth stating plainly, because it is the opposite of what the NOAA query
above might suggest: the lexical proxy inflates the absolute numbers but
does not reorder the models on this corpus. Its failure is a level
problem, not an ordering problem, at least across these four. One corpus
and four models is not enough to claim it never reorders anything.

The default is deliberately **not** switched to the winner. A 1.000 hit@k
on ten queries is precisely the "suspicious 1.0" this eval was rebuilt to
get away from, and a 0.1 doc hit@k difference is one query. Choosing a
model on that evidence would be the same mistake in a new place. The table
is the finding; a model swap needs a query set large enough to support it.

This replaced an earlier version of this eval that scored a suspicious
1.0: 4 queries that were near-restatements of the target term (*"which
datasets mention salinity?"*) against a `top_k` that returned most of the
corpus regardless of the question. Fixing it surfaced a real bug along the way. `app/rag/runtime.py` built each document's text with
`', '.join(row['variables'])` where `variables` was already a
comma-joined string, not a list, so `join` iterated its characters and
every document advertised its variables as `t, i, m, e, ..., o, x, y, g,
e, n` instead of `time, oxygen_corrected`. It still retrieved correctly
often enough to pass the old eval, which is exactly why the old eval
wasn't testing much. The fix also dropped two attributes the raw NOAA
files carry, `title` and `institution`, that turned out to be
generic boilerplate from an unrelated NOAA program and would have made the
retriever's context look wrong to anyone who read it closely.

---
