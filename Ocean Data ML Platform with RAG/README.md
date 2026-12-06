# Ocean Data ML Platform with RAG

![Tests](https://github.com/ntdai95/Resume-Projects/actions/workflows/ocean-tests.yml/badge.svg)

This project is a pipeline that ingests raw NetCDF ocean sensor data from two
independent providers, harmonizes it with Apache Spark, trains an XGBoost
temperature forecaster, and exposes a retrieval-augmented question-answering
interface over the resulting metadata. A FastAPI service and Streamlit demo
sit on top.

Bronze ingestion uses pandas and xarray before Spark harmonizes 10.8 million
observations into the Silver layer and produces a 3,693,068-row Gold forecasting
table. Retrieval reached hit@k 0.9 and term recall 0.85. The forecasting benchmark
also records where persistence beat XGBoost and where air-temperature RMSE improved
by 48% at twelve hours.

```bash
pip install -r requirements.txt
docker compose up -d qdrant
python -m scripts.run_full_pipeline
uvicorn app.main:app
```

---

## Headline result

| Model | RMSE | MAE | R² |
|---|---|---|---|
| Naive persistence (predict = previous reading) | **0.00442** | **0.00198** | **0.99990** |
| XGBoost, default params | 0.01172 | 0.00871 | 0.99932 |
| XGBoost, tuned (Optuna, 25 trials) | 0.00710 | 0.00527 | 0.99975 |

Tuning cuts RMSE by about 39% over the default model, but neither XGBoost
run beats the trivial baseline of repeating the last reading. **Read this alongside the caveat below.** An R² of 0.9997 looks like a strong forecaster
in isolation, and only looks ordinary once it's checked against a model that
learns nothing at all.

<table>
<tr>
<td width="50%"><img src="artifacts/plots/prediction_vs_actual.png" alt="Predicted against actual water temperature on the held-out 20%"></td>
<td width="50%"><img src="artifacts/plots/residuals.png" alt="Residual distribution for the tuned XGBoost model"></td>
</tr>
<tr>
<td><em>Predicted against actual on the held-out final 20%.</em></td>
<td><em>Residuals for the tuned model.</em></td>
</tr>
</table>

---

## The persistence-baseline caveat

Ocean temperature at a few readings per minute barely moves between
consecutive samples, so `lag_1` (the previous reading) is already close to
the physical ceiling on this task. The XGBoost models have that same
`lag_1` value as an input feature, so this isn't a case of the baseline
having information the model lacks. Rather, a tree ensemble approximates a
near-identity function with a finite set of leaf-value outputs, which
introduces a discretization error that copying the previous value exactly
does not have. On a signal this smooth, that quantization error costs more
than a few trees' worth of interaction terms and lag/time features gain
back.

This project keeps the comparison in the README on purpose. A model
metrics report with only the XGBoost numbers would read as a successful
forecaster; checked against persistence, it's evidence that short-horizon
temperature forecasting on this data has very little headroom over "assume
no change," and that headroom is the honest thing to report.

---

## Does a longer horizon or more sensors change the story?

The one-step result above raises an obvious follow-up: does XGBoost close
the gap at a longer forecast horizon, where "assume no change" should
eventually run out of room? And does giving the model the site's other
sensors (salinity and dissolved oxygen, sampled at the same mooring)
help it forecast temperature? `scripts/horizon_experiment.py` tests both:
at seven horizons from 1 second to 2 hours, it trains one XGBoost model on
temperature's own lags and time features, and a second with salinity and
oxygen added, and compares both to persistence under the same chronological
split.

| Horizon | Persistence RMSE | XGBoost (temp only) RMSE | XGBoost (+ salinity, oxygen) RMSE |
|---|---|---|---|
| 1 s | 0.004 | 0.008 | 0.009 |
| 30 s | 0.038 | 0.048 | 0.060 |
| 5 min | 0.094 | 0.281 | 0.322 |
| 15 min | 0.153 | 0.334 | 0.376 |
| 30 min | 0.211 | 0.440 | 0.436 |
| 1 hr | 0.286 | 0.425 | 0.557 |
| 2 hr | 0.392 | 0.681 | 0.714 |

Persistence wins at every horizon tested, and the gap keeps widening instead of
closing. At 1 and 2 hours out, both XGBoost variants post a **negative R²**
(-1.40 for temperature-only, -1.64 with sensor context), worse than
predicting the test set's mean. Adding salinity and oxygen makes the model
worse at five of the seven horizons, not better.

This is a coherent result, not noise. The temperature series over this
six-week window behaves like a smooth, near-diffusive process: the current
reading already carries most of the available information about the near
future, and there is little genuine local trend to extrapolate. The
lag-difference trend feature and the cross-sensor context let XGBoost fit
fine-grained patterns in the training period's chronological 80%; at longer
horizons those patterns increasingly describe training-period noise rather
than anything that recurs in the held-out final 20%, so the model's error compounds while persistence's does not: persistence never had a training period to overfit in the first place. Full numbers, including MAE and R²
at every horizon, are in `artifacts/reports/horizon_experiment.json`; the
error curve is plotted in `artifacts/plots/horizon_experiment.png`.

![RMSE by forecast horizon](artifacts/plots/horizon_experiment.png)

The practical conclusion: for this sensor, at these horizons, engineered
features and multi-sensor context measurably hurt point-forecast accuracy
instead of helping it. That's a more useful result to publish than either
the original 0.9999 R² or a model that quietly beat a baseline nobody
checked.

---

## Testing the method on a signal that should be forecastable

Everything above says persistence wins because subsurface ocean temperature
is close to a random walk at these sampling rates: there's no local trend
to extrapolate. That's a claim about the *signal*, not a limitation of
XGBoost or the feature set, and it's worth checking against a series that
has a real, physically obvious predictable component. `scripts/air_temperature_benchmark.py`
runs the identical persistence-vs-XGBoost comparison, at horizons from 1
minute to 24 hours, against air temperature from ONC's [Baynes Sound
meteorological station](https://dap.oceannetworks.ca/erddap/tabledap/scalar_1203278.html)
(same regional network, ~4.5 months at 1-minute resolution, pulled live
from ONC's ERDDAP server, not the fixed NetCDF snapshots in
`data/raw/`), a signal with an obvious deterministic
driver, the daily solar heating cycle, that a naive "assume no change"
forecast has no way to anticipate.

| Horizon | Persistence RMSE | XGBoost (air temp only) | XGBoost (+ pressure, wind) |
|---|---|---|---|
| 1 min | 0.079 | 0.124 | 0.123 |
| 15 min | 0.411 | 0.498 | 0.494 |
| 1 hr | 0.829 | 0.884 | 0.833 |
| 3 hr | 1.640 | 1.217 | 1.171 |
| 6 hr | 2.556 | 1.673 | 1.599 |
| 12 hr | 3.509 | 2.054 | **1.823** |
| 24 hr | 1.460 | 1.957 | 1.531 |

This is the crossover the ocean data never showed. Persistence wins at sub-hour horizons (nothing beats "no change" a minute from now) but
loses decisively from 3 hours out: at 6 and 12 hours its R² is actually
**negative** (-0.57 and -1.95), while XGBoost with pressure and wind stays
positive (0.39 and 0.20) and cuts RMSE by up to 48% at the 12-hour mark.

### Which of those gaps are real

Every number above is a point estimate on one chronological split, and the
sign changes four times down the table, which is exactly when a
significance test earns its keep. `scripts/air_temperature_significance.py`
runs a Diebold-Mariano test per horizon on the squared-error loss
differential, with the Harvey-Leybourne-Newbold small-sample correction.
Because h-step-ahead errors are serially correlated by construction, the
variance is a Newey-West sum over h-1 lags (capped at 200, and the cap is
reported in the output) rather than the raw variance, which would overstate
significance badly at the long horizons.

| Horizon | RMSE change | p | Verdict |
|---|---|---|---|
| 1 min | -55.3% | 7e-83 | persistence better |
| 15 min | -20.3% | 1e-09 | persistence better |
| 1 hr | -0.4% | **0.92** | **no significant difference** |
| 3 hr | +28.6% | 2e-05 | XGBoost better |
| 6 hr | +37.4% | 6e-07 | XGBoost better |
| 12 hr | +48.1% | 2e-09 | XGBoost better |
| 24 hr | -4.9% | **0.60** | **no significant difference** |

The headline 48% at twelve hours survives the test. Two of the four
horizons where persistence appears to win are not distinguishable from a
tie, and that corrects what an earlier version of this section claimed:
persistence does **not** measurably recover at 24 hours. "Same time
yesterday" should be a strong forecast for a diurnal signal, and none of
this model's features (lags of a few minutes, plus categorical hour and
day) give it an equivalent to that literal day-old reading, so the
recovery was a plausible story. The test says the -4.9% it rested on is
noise. The honest reading of the table is three genuine wins, two genuine
losses, and two ties. Full output, including the DM statistic and the lag
count used at each horizon, is in
`artifacts/reports/air_temperature_significance.json`.

Cross-sensor context helps here, consistently, which is the opposite of
the ocean result: barometric pressure trend is a standard meteorological
predictor of near-term temperature change, so adding it exploits a
real physical relationship, not noise the training period won't repeat. Full metrics (RMSE, MAE, R² at every horizon) are in
`artifacts/reports/air_temperature_benchmark.json`; the plot is
`artifacts/plots/air_temperature_benchmark.png`.

![Air temperature benchmark](artifacts/plots/air_temperature_benchmark.png)

Together, the two experiments are the actual point: the same pipeline,
unchanged, correctly finds no exploitable structure in one signal and real,
substantial structure in another, for reasons that follow from the physics
of each. That's what "the model works" should mean here: not a single
headline metric, but a method that gets the right answer on both a
negative and a positive case.

---

## RAG retrieval

The corpus is small by construction, 6 source files plus 4 experiment
reports (model metrics, hyperparameter search, and both horizon
benchmarks), so a retrieval eval here can't claim what a large-scale
benchmark would. It's sized and scored to be honest about that, not to produce a clean
number: `scripts/run_rag_benchmark.py` runs 10
natural-language questions (not paraphrases of the target labels, and
covering every document at least once) at `top_k=2`, a real filter against
a 10-document corpus, unlike the `top_k=5` an earlier version used,
which returned half the corpus on every query regardless of relevance.

| Metric | Value | What it scores against |
|---|---|---|
| hit@k | 0.9 (9/10) | expected keywords appearing in the retrieved text |
| term recall | 0.85 | fraction of those keywords found |
| doc hit@k | **0.8 (8/10)** | ground-truth document ids |
| recall@k | 0.8 | ground-truth document ids |
| MRR | 0.7 | rank of the correct document |
| nDCG@k | 0.726 | rank of the correct document |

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

## System architecture

```
Raw Ocean Data: NOAA + ONC NetCDF
        |
        v
NetCDF Extraction + SHA256 Source Manifest
        |
        v
Bronze Layer
        |
        +-----------------------------+
        |                             |
        v                             v
Spark Harmonization             Metadata Documents
        |                             |
        v                             v
Silver Layer                    Text Chunking
        |                             |
        v                             v
Spark Feature Engineering       Sentence-Transformer Embeddings
        |                             |
        v                             v
Gold Feature Table              Qdrant / FAISS Vector Index
        |                             |
        v                             v
XGBoost Forecasting             Vector Search
        |                             |
        v                             v
Optuna + MLflow Tracking        RAG Context Retrieval
        |                             |
        v                             v
FastAPI /predict + /metrics     FastAPI /search + /ask
        |                             |
        +-------------+---------------+
                      |
                      v
              Streamlit Demo UI
```

One shared ingestion pipeline (raw NetCDF → SHA256-hashed bronze layer →
Spark harmonization) feeds two independent paths: forecasting
(harmonize → feature engineering → XGBoost → `/predict`) and RAG
(metadata → embeddings → vector search → `/ask`).

---

## Repository structure

```
app/
 ├── api/          FastAPI routers: predict, search, ask, metrics, eval, provenance, health
 ├── core/         Settings (.env-driven paths, backend selection)
 ├── ingestion/    NetCDF extraction, SHA256 hashing
 ├── ml/           Training, MLflow experiment tracking
 ├── rag/          Answering, prompt templates, retrieval evaluation, runtime doc loading
 ├── retrieval/    Chunking, embedding, Qdrant/FAISS vector stores, retriever
 ├── spark_jobs/   Harmonization and feature-engineering Spark jobs
 └── main.py

scripts/
 ├── extract_manifest.py       NetCDF -> bronze (observations + metadata + source manifest)
 ├── spark_harmonize.py        bronze -> silver (canonicalize variables, normalize units)
 ├── spark_build_features.py   silver -> gold (lag/time features for temperature)
 ├── train_baseline_model.py   Gold table -> XGBoost baseline, logged to MLflow
 ├── evaluate_model.py         Reload the saved model, recompute metrics
 ├── hyperparameter_search.py  Optuna search over XGBoost params
 ├── build_index.py            Metadata + model-report docs -> vector index
 ├── run_rag_benchmark.py      Retrieval eval (lexical hit@k plus doc-level recall@k, MRR, nDCG@k)
 ├── compare_retrievers.py     Scores several embedding models on the same eval set
 ├── air_temperature_significance.py  Diebold-Mariano test per horizon on the air-temperature gap
 ├── horizon_experiment.py       Persistence vs. XGBoost across 7 horizons, with/without sensor context (ocean temperature)
 ├── air_temperature_benchmark.py  Same comparison against ONC's Baynes Sound met station (air temperature)
 └── run_full_pipeline.py      Runs the ingestion-to-RAG steps above in order (the two benchmark scripts above are standalone analyses, run separately)

tests/       7 test modules covering the API, features, hashing, prediction, RAG eval, Spark harmonization, and training
configs/     model_config.yaml (target variable, split fraction, XGBoost params)
notebooks/   Exploratory data checks, model evaluation, RAG demo

data/
 ├── raw/onc/, raw/noaa/   Source NetCDF files (not tracked; 2 of 6 withdrawn upstream)
 ├── bronze/               Extracted observations + metadata (not tracked; 136 MB single file)
 ├── silver/               Harmonized: canonical names, normalized units (TRACKED, zstd, 93 MB)
 ├── gold/                 Feature table for training (not tracked; `make features` rebuilds it)
 └── manifests/            source_manifest.jsonl (TRACKED, 18.7 KB, cannot be regenerated)

artifacts/   MLflow runs, saved models, evaluation reports (tracked in git)
streamlit_app.py
Dockerfile           Builds the API image
docker-compose.yml   qdrant + api services
```

---

## Tech stack

Python 3.11, Apache Spark, XGBoost, Optuna, MLflow, FastAPI, Streamlit,
Sentence Transformers, Qdrant (default) or FAISS, Ollama, Docker.

---

## Data

Two providers, six NetCDF files, ~10.8M raw observations after ingestion:

| Provider | Variable | File | Rows |
|---|---|---|---|
| ONC | Dissolved oxygen | `onc_oxygen.nc` | 3,552,866 |
| ONC | Salinity | `onc_salinity.nc` | 3,547,928 |
| ONC | Temperature (K) | `onc_temperature.nc` | 3,547,928 |
| NOAA | Sea surface temperature (°C) | `noaa_sst.nc` | 145,152 |
| NOAA | Barometric pressure | `noaa_pressure.nc` | 75 |
| NOAA | Wind speed | `noaa_wind.nc` | 145 |

The forecaster targets sea water temperature specifically, combining the
ONC and NOAA temperature series (harmonized to a common `degC` unit) into
one 3,693,068-row feature table spanning 2021-05-05 to 2021-06-15. The
other three variables flow through ingestion and harmonization and are
searchable via `/search` and `/ask`, but are not part of the forecasting
target.

Every raw file is SHA256-hashed on ingestion (`app/ingestion/hashing.py`)
and recorded in `data/manifests/source_manifest.jsonl`, so `/provenance`
can trace any prediction or document back to the exact source file it came
from.

### Running it without the 340 MB download

The six NetCDF files total about 340 MB and are not in git, which used to
mean a clone could not run the pipeline at all. `data/sample/raw/` now
carries a 2,000-row slice of each file (392 KB for all six), with the
global attributes kept intact so the RAG corpus text, the device names and
the DOIs are all still real:

```bash
DATA_DIR=data/sample python -m scripts.extract_manifest
DATA_DIR=data/sample python -m scripts.run_rag_benchmark
```

That builds the same 10-document corpus (6 sources plus 4 experiment
reports) and runs the retrieval benchmark end to end. It is a slice, not a
substitute: the forecasting numbers in this README come from the full
series and the sample is far too short to reproduce them.

`DATA_DIR` now actually relocates the data layer. It previously moved only
`settings.data_dir` while every other path kept a hardcoded `./data/...`
default, so setting it looked supported and did close to nothing.

A seventh source, ONC's Baynes Sound meteorological station (~120k rows,
1-minute resolution, pulled live from ONC's public ERDDAP server), backs
the air temperature comparison in `scripts/air_temperature_benchmark.py`.
It's independent of the six files above, CSV instead of NetCDF, and not
part of the Bronze/Silver/Gold pipeline, so it isn't in this table or the
SHA256 manifest.

### Where the data comes from

Each NetCDF file carries its own citation in its global attributes, pulled
directly from `data/manifests/source_manifest.jsonl`:

| File | Source |
|---|---|
| `onc_oxygen.nc` | [doi.org/10.34943/922beebb-a573-477a-9b12-8d0d63b977a3](https://doi.org/10.34943/922beebb-a573-477a-9b12-8d0d63b977a3) (Ocean Networks Canada) |
| `onc_salinity.nc`, `onc_temperature.nc` | [doi.org/10.34943/39c52da2-0fd7-46d1-88a3-57d284b78d77](https://doi.org/10.34943/39c52da2-0fd7-46d1-88a3-57d284b78d77) (Ocean Networks Canada) |
| `noaa_pressure.nc`, `noaa_sst.nc` | [fisheries.noaa.gov/.../deep-sea-coral-habitat](https://www.fisheries.noaa.gov/national/habitat-conservation/deep-sea-coral-habitat) (NOAA reference embedded in the file). **The underlying ERDDAP datasets have since been withdrawn**; see [below](#re-downloading-the-six-files-and-what-no-longer-resolves) |
| `noaa_wind.nc` | [coastalscience.noaa.gov/.../pmn](https://coastalscience.noaa.gov/monitoring-and-assessments/pmn/) (NOAA reference embedded in the file) |
| Baynes Sound met station (air temperature) | [dap.oceannetworks.ca/erddap/tabledap/scalar_1203278](https://dap.oceannetworks.ca/erddap/tabledap/scalar_1203278.html) (Ocean Networks Canada ERDDAP; `scripts/air_temperature_benchmark.py` downloads this one directly) |

Both networks also expose full search catalogs for finding other stations
or variables: [ONC's ERDDAP](https://dap.oceannetworks.ca/erddap/index.html)
and [NOAA's ERDDAP](https://www.ncei.noaa.gov/erddap/index.html).

### Re-downloading the six files, and what no longer resolves

ERDDAP records the request it served in each file's `history` global
attribute, so the manifest preserves not just what the data is but how it
was asked for. These are the exact queries behind the six files, with the same
variable selection and the same 2021-05-04 to 2021-06-15 window:

```bash
W='time%3E=2021-05-04T22%3A30%3A00.000Z&time%3C=2021-06-15T17%3A30%3A00.000Z'
O=https://dap.oceannetworks.ca/erddap/tabledap
N=https://www.ncei.noaa.gov/erddap/tabledap

curl -o data/raw/onc/onc_oxygen.nc      "$O/scalar_1206034.nc?time%2Coxygen_corrected%2Clatitude%2Clongitude&$W"
curl -o data/raw/onc/onc_salinity.nc    "$O/scalar_1205756.nc?time%2Csalinity%2Clatitude%2Clongitude&$W"
curl -o data/raw/onc/onc_temperature.nc "$O/scalar_1205756.nc?time%2CTemperature%2Clatitude%2Clongitude&$W"
curl -o data/raw/noaa/noaa_wind.nc      "$N/bedi_PMN.nc?time%2Clatitude%2Clongitude%2Cwindspeed&$W"
```

Oxygen comes from a different ONC device (`scalar_1206034`, a Sea-Bird
SBE 63) than salinity and temperature (`scalar_1205756`, a Sea-Bird
SeaCAT SBE19plus), which is why those two share a DOI and oxygen has its
own.

**Two of the six sources are no longer retrievable.** As of 2026-12-05,
NOAA's ERDDAP answers `Not Found: Currently unknown datasetID` for both:

| File | Withdrawn dataset ID | Was |
|---|---|---|
| `noaa_pressure.nc` | `CRCP_Carbonate_Chemistry_Atlantic` | Barometric pressure, 75 rows |
| `noaa_sst.nc` | `CRCP_Subsurface_Temp_USVI` | Sea surface temperature, 145,152 rows |

Searching NCEI's ERDDAP for `carbonate`, `USVI` and `subsurface_temp`
returns no matches, so these were withdrawn rather than renamed. The IDs
are kept here because a withdrawn identifier is still the correct citation
of record, and it is what NOAA would need to locate the series in its
archive. No substitute dataset is listed: the numbers in this README were
computed from those specific files, and pointing at a similar-looking
series would quietly break the provenance chain rather than restore it.

This is why `data/silver/` is tracked in git. The harmonized layer those
two files fed into is committed, so the project rebuilds without them.

### Running the full pipeline from the committed silver layer

`data/silver/` holds all 10,794,094 harmonized rows, every one of the
five canonical variables rather than just the forecasting target:

| Variable | Rows |
|---|---|
| `sea_water_temperature` | 3,693,080 |
| `oxygen_corrected` | 3,552,866 |
| `sea_water_salinity` | 3,547,928 |
| `windspeed` | 145 |
| `Pressure_db` | 75 |

It is stored as zstd-compressed parquet (93 MB, down from 179 MB as
Spark's default snappy, with identical rows and 46% less on disk).
**There is nothing
to unzip.** The compression is internal to the parquet format and both
Spark and pyarrow read the codec out of the file footer, so a clone runs
the pipeline directly:

```bash
make features    # silver -> gold, rebuilds the feature table
make train
make evaluate
make index       # builds the RAG corpus from data/manifests/
make benchmark
```

`make harmonize` is the one step a clone cannot run, since it reads
`data/bronze/` and bronze is not tracked: its `observations.parquet` is a
single 136 MB file, past GitHub's 100 MB per-file ceiling. Rebuilding
bronze needs the raw NetCDF, which is where the two withdrawn NOAA
datasets bite. Everything downstream of harmonization runs from the
committed silver layer.

`data/gold/` is deliberately **not** tracked: it is silver filtered to
temperature, so `make features` regenerates it in one step and committing
both would duplicate 95 MB. `data/manifests/` is tracked despite being
18.7 KB, because it is the one artifact that cannot be regenerated from
anything in the repo: `extract_manifest` builds it from the raw `.nc`
files, and `load_docs()` builds the RAG corpus from it.

Expect a fresh download of the four surviving files to produce a
**different** SHA256 from the manifest even when the observations match:
ERDDAP stamps the generation time into the `history` attribute it writes,
so the bytes differ by construction. The manifest hashes authenticate the
archived copies and let `/provenance` tie a prediction to a specific file;
they are not a checksum you can verify a re-download against.

---

## Environment setup

```bash
py -3.11 -m venv .venv
.\.venv\Scripts\activate       # Windows
source .venv/bin/activate      # Mac/Linux
pip install -r requirements.txt
```

Create `.env`:

```
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2

LLM_PROVIDER=ollama
LLM_MODEL=llama3
OLLAMA_BASE_URL=http://localhost:11434

DATA_DIR=./data

VECTOR_BACKEND=qdrant
QDRANT_URL=http://localhost:6333
QDRANT_COLLECTION=ocean_metadata

MLFLOW_TRACKING_URI=./artifacts/mlruns
```

Also requires Docker (for Qdrant), Ollama (`ollama pull llama3`), and a
Java runtime (for Spark).

---

## Running it

```bash
docker compose up -d qdrant       # vector store
ollama run llama3                 # local LLM for /ask
python -m scripts.run_full_pipeline
uvicorn app.main:app              # http://127.0.0.1:8000/docs
streamlit run streamlit_app.py    # http://localhost:8501, separate terminal
```

The API and the vector store are both containerized (`Dockerfile`,
`docker-compose.yml`); Spark, training, and the benchmark scripts are not. They are one-off batch jobs rather than long-running services, and run directly
against the host Python environment. Once the pipeline above has produced
`data/` and `artifacts/` on the host, `docker compose up -d` starts both
containers, mounting those directories in read-write so the API serves
whatever the host-run pipeline last produced:

```bash
docker compose up -d              # qdrant + the FastAPI service, http://localhost:8000/docs
```

API endpoints: `/health`, `/predict`, `/metrics`, `/search`, `/ask`,
`/provenance/{variable}`, `/eval/retrieval`.

Tests: `python -m pytest -q`.

Horizon/context experiment (needs `data/silver/` populated, from
`run_full_pipeline` or `spark_harmonize` alone): `python -m scripts.horizon_experiment`.

Air temperature benchmark (downloads its own CSV from ONC's ERDDAP server
on first run, see the script for the source URL):
`python -m scripts.air_temperature_benchmark`.

To rebuild from scratch, delete `data/bronze/`, `data/silver/`,
`data/gold/`, `data/manifests/`, `data/index/`, `artifacts/`, then rerun
`python -m scripts.run_full_pipeline`.

---

## Demo

Every screenshot below is the running service, executed through its own Swagger UI at
`http://localhost:8000/docs`. Start the stack first:

```bash
docker compose up -d          # API on :8000, Qdrant on :6333
```

`/ask` additionally needs Ollama on the host with the `llama3` model pulled; the compose
file points the container at `host.docker.internal:11434`.

### The API surface

The service exposes eight endpoints, each self-documenting through FastAPI's generated OpenAPI schema.

![The API surface](docs/demo/00_overview.png)

### `GET /health`

This is the liveness check. It returns once the RAG runtime has finished loading on startup.

![GET /health](docs/demo/health.png)

### `GET /provenance/{variable}`

This endpoint answers the lineage question, and it is the clearest demonstration of what harmonization did. ONC called it `Temperature` in `onc_temperature.nc`, NOAA called it `TEMP_C` in `noaa_sst.nc`, and both rows record the transform that mapped them onto one canonical variable. The lookup resolves across 10.79M rows in the silver table.

![GET /provenance/{variable}](docs/demo/provenance.png)

### `GET /search`

This endpoint runs dense retrieval over the indexed metadata and reports. Asked which sensor measured dissolved oxygen, the oxygen manifest comes back first at 0.62, against 0.35 for the next hit. That gap is wide enough to show the ranking is doing real work. All three hits are shown with their scores, source files and matched text.

![GET /search](docs/demo/search.png)

### `POST /ask`

This endpoint answers a question with retrieval-augmented generation. The response carries the generated answer and every chunk it was grounded in, so you can check the answer instead of trusting it. The check is easy to run here. Every claim the answer makes appears word for word in the top-ranked chunk below it, including `oxygen_corrected`, the file `onc_oxygen.nc`, and the Sea-Bird SBE 63 sensor 631500. `llama3` runs locally through Ollama and answers in about a minute on CPU.

![POST /ask](docs/demo/ask.png)

### `POST /eval/retrieval`

This endpoint scores the retriever against the held-out query set instead of assuming it works, and it writes the result to disk. Called with no arguments it uses the project's own default `top_k`, which is what the hit@k 0.9 and term recall 0.85 quoted above were measured at. A larger `top_k` flatters both numbers, so the default is the one worth publishing.

![POST /eval/retrieval](docs/demo/eval_retrieval.png)

### `POST /predict`

This endpoint returns a single-point forecast from the tuned model. The caller supplies the lag features, which is what makes the persistence caveat above so concrete: `lag_1` carries most of the answer.

![POST /predict](docs/demo/predict.png)

### `GET /forecast`

This endpoint returns the stored evaluation report for the forecasting model, along with the path of the artifact it describes.

![GET /forecast](docs/demo/forecast.png)

### `GET /metrics`

This endpoint reports both halves of the system in one place, the forecasting metrics and the retrieval metrics.

![GET /metrics](docs/demo/metrics.png)

---

## Limitations

- No forecast horizon tested (1 second to 2 hours) beats naive persistence on this ocean temperature sensor; the deployed `/predict` model is a working pipeline, not a genuinely predictive one. (Air temperature at the same regional network does show real forecasting skill at 3-12 hour horizons (see above) but that comparison isn't wired into the API.)
- The core ocean pipeline covers one region and six weeks of data, so it does not test generalization across seasons or locations. The air temperature comparison covers a different four-and-a-half-month window at a nearby site, not the same period.
- RAG evaluation is 10 hand-written queries over a 10-document corpus, not a large-scale benchmark. See the caveats in the RAG retrieval section above.
- Spark runs on a single machine (`local[*]`), not on a real cluster.
