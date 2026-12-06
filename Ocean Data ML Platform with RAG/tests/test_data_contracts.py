import pandas as pd

from app.validation.contracts import (
    GOLD_SCHEMA,
    SILVER_SCHEMA,
    check_temperature_is_celsius,
    check_units_are_normalized,
    validate,
)

SILVER_CHECKS = (check_temperature_is_celsius, check_units_are_normalized)


def silver_row(**overrides):
    row = {
        "value": 300.15,
        "normalized_value": 27.0,
        "source_variable": "Temperature",
        "source_file": "onc_temperature.nc",
        "dataset_id": "onc",
        "canonical_variable": "sea_water_temperature",
        "normalized_unit": "degC",
        "provenance_transform": "canonicalize_and_normalize",
        "latitude": 49.0,
        "longitude": -124.0,
    }
    row.update(overrides)
    return pd.DataFrame([row])


def test_a_well_formed_silver_row_passes():
    assert validate(silver_row(), SILVER_SCHEMA, SILVER_CHECKS) == []


def test_unconverted_kelvin_is_caught():
    errors = validate(
        silver_row(normalized_value=300.15, normalized_unit="K"), SILVER_SCHEMA, SILVER_CHECKS
    )

    assert any("Kelvin conversion" in e for e in errors)
    assert any("non-degC" in e for e in errors)


def test_unknown_canonical_variable_is_caught():
    errors = validate(silver_row(canonical_variable="dissolved_oxygen"), SILVER_SCHEMA)

    assert any("canonical_variable" in e for e in errors)


def test_unknown_provider_is_caught():
    errors = validate(silver_row(dataset_id="ecmwf"), SILVER_SCHEMA)

    assert any("dataset_id" in e for e in errors)


def test_coordinates_outside_the_globe_are_caught():
    errors = validate(silver_row(latitude=131.0), SILVER_SCHEMA)

    assert any("latitude" in e for e in errors)


def test_a_missing_provenance_stamp_is_caught():
    errors = validate(silver_row(provenance_transform="something_else"), SILVER_SCHEMA)

    assert any("provenance_transform" in e for e in errors)


def test_validate_reports_every_failure_at_once():
    errors = validate(
        silver_row(dataset_id="ecmwf", latitude=131.0, canonical_variable="nope"),
        SILVER_SCHEMA,
    )

    assert len(errors) >= 3


def test_gold_rejects_an_impossible_hour():
    gold = pd.DataFrame(
        [
            {
                "normalized_value": 12.0,
                "canonical_variable": "sea_water_temperature",
                "hour": 25,
                "dayofyear": 150,
            }
        ]
    )

    assert any("hour" in e for e in validate(gold, GOLD_SCHEMA))


def test_gold_rejects_a_non_temperature_variable():
    gold = pd.DataFrame(
        [
            {
                "normalized_value": 35.0,
                "canonical_variable": "sea_water_salinity",
                "hour": 3,
                "dayofyear": 150,
            }
        ]
    )

    assert any("canonical_variable" in e for e in validate(gold, GOLD_SCHEMA))
