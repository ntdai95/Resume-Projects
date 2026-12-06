"""Behavioural tests for the Silver harmonization step.

test_spark_harmonize.py already checks the job runs and emits the expected
columns. This file checks the transform is *correct*, since the headline claim
of the Silver layer is that two providers end up on canonical variable names
and a common degC unit. Everything shares one Spark session because session
startup dominates the runtime of these tests.
"""

import os
import sys

import pytest
from pyspark.sql import SparkSession

from app.spark_jobs.harmonize import harmonize_observations

os.environ["PYSPARK_PYTHON"] = sys.executable
os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable


@pytest.fixture(scope="module")
def spark():
    session = SparkSession.builder.master("local[1]").appName("test-harmonize-units").getOrCreate()
    yield session
    session.stop()


def _harmonize(spark, rows):
    out = harmonize_observations(spark.createDataFrame(rows)).collect()
    return {r["source_variable"]: r for r in out}


def test_kelvin_is_converted_to_celsius(spark):
    """The ONC temperature series arrives in K and must land in degC."""
    rows = [{"source_variable": "Temperature", "units": "K", "value": 300.15}]
    r = _harmonize(spark, rows)["Temperature"]

    assert r["canonical_variable"] == "sea_water_temperature"
    assert r["normalized_unit"] == "degC"
    assert r["normalized_value"] == pytest.approx(27.0)
    # The raw reading must survive untouched next to the normalized one,
    # otherwise provenance cannot show what the sensor actually reported.
    assert r["value"] == pytest.approx(300.15)


def test_celsius_keeps_its_value_but_normalizes_its_unit(spark):
    """NOAA's TEMP_C is already Celsius: relabel the unit, do not subtract."""
    rows = [
        {"source_variable": "TEMP_C", "units": "C", "value": 27.0},
        {"source_variable": "temp", "units": "degC", "value": 12.5},
    ]
    out = _harmonize(spark, rows)

    for key, expected in (("TEMP_C", 27.0), ("temp", 12.5)):
        assert out[key]["canonical_variable"] == "sea_water_temperature"
        assert out[key]["normalized_unit"] == "degC"
        assert out[key]["normalized_value"] == pytest.approx(expected)


def test_variable_names_are_matched_case_insensitively(spark):
    """Providers disagree on capitalisation; the mapping lowercases first."""
    rows = [
        {"source_variable": "Temperature", "units": "degC", "value": 1.0},
        {"source_variable": "TEMP_C", "units": "degC", "value": 1.0},
        {"source_variable": "water_temp", "units": "degC", "value": 1.0},
        {"source_variable": "Salinity", "units": "psu", "value": 35.0},
    ]
    out = _harmonize(spark, rows)

    assert out["Temperature"]["canonical_variable"] == "sea_water_temperature"
    assert out["TEMP_C"]["canonical_variable"] == "sea_water_temperature"
    assert out["water_temp"]["canonical_variable"] == "sea_water_temperature"
    assert out["Salinity"]["canonical_variable"] == "sea_water_salinity"


def test_kelvin_conversion_only_applies_to_temperature(spark):
    """A non-temperature variable whose unit happens to read "k" must not be
    shifted by 273.15. The guard is `is_temperature & is_kelvin`."""
    rows = [{"source_variable": "salinity", "units": "k", "value": 35.0}]
    r = _harmonize(spark, rows)["salinity"]

    assert r["canonical_variable"] == "sea_water_salinity"
    assert r["normalized_value"] == pytest.approx(35.0)
    assert r["normalized_unit"] == "k"


def test_unmapped_variables_pass_through_unchanged(spark):
    """Pressure_db and windspeed have no canonical mapping, so they keep their
    source name. This is what the committed Silver layer actually contains, and
    the test exists so a future mapping change is a deliberate, visible edit.

    Note `oxygen_corrected`: the mapping covers "oxygen", "dissolved_o2" and
    "do", none of which match the ONC variable name, so the oxygen branch never
    fires on the real data and the column stays `oxygen_corrected`.
    """
    rows = [
        {"source_variable": "Pressure_db", "units": "db", "value": 10.0},
        {"source_variable": "windspeed", "units": "m s-1", "value": 5.0},
        {"source_variable": "oxygen_corrected", "units": "ml/l", "value": 4.2},
    ]
    out = _harmonize(spark, rows)

    for key in ("Pressure_db", "windspeed", "oxygen_corrected"):
        assert out[key]["canonical_variable"] == key
        assert out[key]["normalized_value"] == pytest.approx(out[key]["value"])


def test_every_row_is_stamped_with_its_transform(spark):
    """Provenance depends on this column being present on all rows."""
    rows = [
        {"source_variable": "Temperature", "units": "K", "value": 300.0},
        {"source_variable": "windspeed", "units": "m s-1", "value": 5.0},
    ]
    out = harmonize_observations(spark.createDataFrame(rows)).collect()

    assert {r["provenance_transform"] for r in out} == {"canonicalize_and_normalize"}
