import os
import sys

import pytest
from pyspark.sql import SparkSession

from app.spark_jobs.harmonize import harmonize_observations

os.environ["PYSPARK_PYTHON"] = sys.executable
os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable


@pytest.fixture(scope="module")
def spark():
    session = SparkSession.builder.master("local[1]").appName("test-units").getOrCreate()
    yield session
    session.stop()


def harmonized(spark, rows):
    out = harmonize_observations(spark.createDataFrame(rows)).collect()
    return {r["source_variable"]: r for r in out}


def test_kelvin_converts_to_celsius(spark):
    out = harmonized(spark, [{"source_variable": "Temperature", "units": "K", "value": 300.15}])
    r = out["Temperature"]

    assert r["canonical_variable"] == "sea_water_temperature"
    assert r["normalized_unit"] == "degC"
    assert r["normalized_value"] == pytest.approx(27.0)
    assert r["value"] == pytest.approx(300.15)


def test_celsius_keeps_its_value(spark):
    out = harmonized(
        spark,
        [
            {"source_variable": "TEMP_C", "units": "C", "value": 27.0},
            {"source_variable": "temp", "units": "degC", "value": 12.5},
        ],
    )

    for key, expected in (("TEMP_C", 27.0), ("temp", 12.5)):
        assert out[key]["canonical_variable"] == "sea_water_temperature"
        assert out[key]["normalized_unit"] == "degC"
        assert out[key]["normalized_value"] == pytest.approx(expected)


def test_variable_names_match_case_insensitively(spark):
    out = harmonized(
        spark,
        [
            {"source_variable": "Temperature", "units": "degC", "value": 1.0},
            {"source_variable": "TEMP_C", "units": "degC", "value": 1.0},
            {"source_variable": "water_temp", "units": "degC", "value": 1.0},
            {"source_variable": "Salinity", "units": "psu", "value": 35.0},
        ],
    )

    assert out["Temperature"]["canonical_variable"] == "sea_water_temperature"
    assert out["TEMP_C"]["canonical_variable"] == "sea_water_temperature"
    assert out["water_temp"]["canonical_variable"] == "sea_water_temperature"
    assert out["Salinity"]["canonical_variable"] == "sea_water_salinity"


def test_kelvin_shift_skips_non_temperature(spark):
    # Guarded by is_temperature & is_kelvin, so a salinity row whose unit reads
    # "k" must not lose 273.15.
    out = harmonized(spark, [{"source_variable": "salinity", "units": "k", "value": 35.0}])
    r = out["salinity"]

    assert r["canonical_variable"] == "sea_water_salinity"
    assert r["normalized_value"] == pytest.approx(35.0)
    assert r["normalized_unit"] == "k"


def test_single_provider_variables_keep_their_source_name(spark):
    # Pins what the committed Silver layer holds, so adding a mapping for any
    # of these is a deliberate edit rather than a silent relabelling.
    out = harmonized(
        spark,
        [
            {"source_variable": "Pressure_db", "units": "db", "value": 10.0},
            {"source_variable": "windspeed", "units": "m s-1", "value": 5.0},
            {"source_variable": "oxygen_corrected", "units": "ml/l", "value": 4.2},
        ],
    )

    for key in ("Pressure_db", "windspeed", "oxygen_corrected"):
        assert out[key]["canonical_variable"] == key
        assert out[key]["normalized_value"] == pytest.approx(out[key]["value"])


def test_every_row_records_its_transform(spark):
    out = harmonize_observations(
        spark.createDataFrame(
            [
                {"source_variable": "Temperature", "units": "K", "value": 300.0},
                {"source_variable": "windspeed", "units": "m s-1", "value": 5.0},
            ]
        )
    ).collect()

    assert {r["provenance_transform"] for r in out} == {"canonicalize_and_normalize"}
