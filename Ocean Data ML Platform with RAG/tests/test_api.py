from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    """Built without entering the context manager on purpose.

    Doing so would run the lifespan, which calls ensure_rag_ready() and pulls
    in sentence-transformers, torch and faiss. None of the routes exercised
    here need the RAG runtime, and loading an embedding model would turn a
    millisecond test into a slow one that fails whenever a native wheel is
    mismatched. The RAG path has its own tests.
    """
    return TestClient(app)


def test_health(client):
    assert client.get("/health").status_code == 200


def test_health_reports_ok(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_every_router_is_mounted(client):
    """app.main wires eight routers. If one is dropped the service still
    starts and /health still passes, so assert the surface explicitly."""
    paths = client.get("/openapi.json").json()["paths"]
    for expected in (
        "/health",
        "/search",
        "/ask",
        "/provenance/{target_variable}",
        "/eval/retrieval",
        "/forecast",
        "/metrics",
        "/predict",
    ):
        assert expected in paths, f"{expected} is not mounted"


def test_provenance_reports_missing_silver(tmp_path: Path, monkeypatch):
    """The route reads data/silver relative to the working directory, so a
    clone that has not run the pipeline gets a message rather than a stack
    trace."""
    monkeypatch.chdir(tmp_path)
    body = TestClient(app).get("/provenance/sea_water_temperature").json()

    assert body["rows"] == []
    assert "harmoniz" in body["message"]


def test_provenance_filters_by_canonical_variable(tmp_path: Path, monkeypatch):
    """A prediction has to be traceable to the source file it came from, and
    only rows for the requested variable may be returned."""
    silver = tmp_path / "data" / "silver"
    silver.mkdir(parents=True)
    pd.DataFrame(
        {
            "dataset_id": ["onc", "noaa", "onc"],
            "source_file": ["onc_temperature.nc", "noaa_sst.nc", "onc_salinity.nc"],
            "source_variable": ["Temperature", "TEMP_C", "salinity"],
            "canonical_variable": [
                "sea_water_temperature",
                "sea_water_temperature",
                "sea_water_salinity",
            ],
            "provenance_transform": ["canonicalize_and_normalize"] * 3,
            "value": [281.0, 7.9, 35.0],
        }
    ).to_parquet(silver / "harmonized_observations.parquet", index=False)

    monkeypatch.chdir(tmp_path)
    body = TestClient(app).get("/provenance/sea_water_temperature").json()

    assert body["target_variable"] == "sea_water_temperature"
    files = {r["source_file"] for r in body["rows"]}
    assert files == {"onc_temperature.nc", "noaa_sst.nc"}
    assert "onc_salinity.nc" not in files


def test_provenance_of_an_unknown_variable_is_empty_not_an_error(tmp_path: Path, monkeypatch):
    silver = tmp_path / "data" / "silver"
    silver.mkdir(parents=True)
    pd.DataFrame(
        {
            "dataset_id": ["onc"],
            "source_file": ["onc_temperature.nc"],
            "source_variable": ["Temperature"],
            "canonical_variable": ["sea_water_temperature"],
            "provenance_transform": ["canonicalize_and_normalize"],
        }
    ).to_parquet(silver / "harmonized_observations.parquet", index=False)

    monkeypatch.chdir(tmp_path)
    resp = TestClient(app).get("/provenance/not_a_real_variable")

    assert resp.status_code == 200
    assert resp.json()["rows"] == []
