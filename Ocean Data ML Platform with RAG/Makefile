.PHONY: manifest harmonize ingest validate features train evaluate hyperparameters index benchmark compare significance sample clean clean-tracked setup services all all-from-raw api demo test lint typecheck check

manifest:
	python -m scripts.extract_manifest

harmonize:
	python -m scripts.spark_harmonize

# Schema and range contracts at each layer boundary. Writes
# artifacts/reports/data_contracts.json and exits non-zero on a breach.
validate:
	python -m scripts.validate_data

features:
	python -m scripts.spark_build_features

train:
	python -m scripts.train_baseline_model

evaluate:
	python -m scripts.evaluate_model

hyperparameters:
	python -m scripts.hyperparameter_search

index:
	python -m scripts.build_index

benchmark:
	python -m scripts.run_rag_benchmark

compare:
	python -m scripts.compare_retrievers

significance:
	python -m scripts.air_temperature_significance

# Same corpus and benchmark from the committed 392 KB slice, no download.
sample:
	DATA_DIR=data/sample python -m scripts.extract_manifest
	DATA_DIR=data/sample python -m scripts.run_rag_benchmark

# Only the regenerable layers. data/silver/ and data/manifests/ are tracked in
# git and the manifest cannot be rebuilt without the raw .nc files, two of
# which are withdrawn upstream, so clean must not touch them.
clean:
	rm -rf data/bronze/*
	rm -rf data/gold/*
	rm -rf artifacts/models/*
	rm -rf artifacts/reports/*
	rm -rf artifacts/plots/*

# Wipes the tracked layers too. Only safe with the raw NetCDF on hand, and
# `git restore` is the easier way back.
clean-tracked: clean
	rm -rf data/silver/*
	rm -rf data/manifests/*

setup:
	pip install -r requirements.txt

services:
	docker compose up -d qdrant

# What a fresh clone can run. data/silver/ is tracked, so everything from
# feature building onward works without the raw NetCDF.
all: validate features train evaluate hyperparameters index benchmark

# The two steps a clone cannot run: extract_manifest reads the raw .nc files
# (two of the six are withdrawn upstream) and spark_harmonize reads
# data/bronze/, untracked because observations.parquet is a single 136 MB file.
ingest: manifest harmonize

all-from-raw: ingest all

lint:
	ruff check app scripts tests
	ruff format --check app scripts tests

typecheck:
	mypy app scripts

check: lint typecheck test

api:
	uvicorn app.main:app

demo:
	streamlit run streamlit_app.py

test:
	python -m pytest -q