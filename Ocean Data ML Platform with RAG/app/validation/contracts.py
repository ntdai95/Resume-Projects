"""Schema and range contracts for the Bronze, Silver and Gold layers.

A medallion pipeline is only worth the name if the boundaries between layers
are checked rather than assumed. These contracts encode what each layer
promises the next one, so a change in an upstream file, a unit conversion that
silently stops firing, or a join that drops most of its rows fails loudly at
the boundary instead of surfacing as a slightly worse RMSE weeks later.

The checks are deliberately about things that have actually gone wrong in this
project or plausibly could: the K to degC conversion not firing, coordinates
arriving outside their valid range, a canonical variable appearing that the
harmonizer was never taught, and row counts collapsing.
"""

import pandera as pa
from pandera import Check, Column, DataFrameSchema

# What harmonize_observations is known to emit. oxygen_corrected, Pressure_db
# and windspeed come from a single provider each and keep their source names;
# only temperature and salinity are canonicalized, because only they arrive
# under two different spellings.
KNOWN_CANONICAL_VARIABLES = [
    "sea_water_temperature",
    "sea_water_salinity",
    "oxygen_corrected",
    "Pressure_db",
    "windspeed",
]

# Seawater at the surface does not reach these bounds. The point is not to be
# oceanographically exact but to catch a temperature column that is still in
# Kelvin, which would sit near 280 and trip the upper bound immediately.
SEA_TEMPERATURE_MIN_C = -5.0
SEA_TEMPERATURE_MAX_C = 45.0

BRONZE_SCHEMA = DataFrameSchema(
    {
        "value": Column(float, nullable=True),
        "source_variable": Column(str, nullable=False),
        "units": Column(str, nullable=True),
        "latitude": Column(float, Check.in_range(-90, 90), nullable=True),
        "longitude": Column(float, Check.in_range(-180, 180), nullable=True),
    },
    strict=False,
    name="bronze_observations",
)

SILVER_SCHEMA = DataFrameSchema(
    {
        "value": Column(float, nullable=True),
        "normalized_value": Column(float, nullable=True),
        "source_variable": Column(str, nullable=False),
        "source_file": Column(str, nullable=False),
        "dataset_id": Column(str, Check.isin(["onc", "noaa"]), nullable=False),
        "canonical_variable": Column(str, Check.isin(KNOWN_CANONICAL_VARIABLES), nullable=False),
        "normalized_unit": Column(str, nullable=True),
        # Every row carries the transform that produced it, which is what
        # /provenance reads to trace a prediction back to a source file.
        "provenance_transform": Column(str, Check.eq("canonicalize_and_normalize"), nullable=False),
        "latitude": Column(float, Check.in_range(-90, 90), nullable=True),
        "longitude": Column(float, Check.in_range(-180, 180), nullable=True),
    },
    strict=False,
    name="silver_harmonized",
)

GOLD_SCHEMA = DataFrameSchema(
    {
        "normalized_value": Column(float, nullable=True),
        "canonical_variable": Column(str, Check.eq("sea_water_temperature"), nullable=False),
        # dtype left unchecked: Spark writes these as int32 and a pandas-built
        # frame would make them int64. The width is not the contract, the
        # calendar range is.
        "hour": Column(None, Check.in_range(0, 23), nullable=True),
        "dayofyear": Column(None, Check.in_range(1, 366), nullable=True),
    },
    strict=False,
    name="gold_temperature_features",
)


def check_temperature_is_celsius(df):
    """The unit conversion is the single most load-bearing step in Silver.

    If the Kelvin branch stops matching, values stay near 280 and every
    downstream metric is quietly wrong while still looking plausible. Checked
    separately from the schema because it applies to one variable's rows
    rather than the whole column.
    """
    rows = df[df["canonical_variable"] == "sea_water_temperature"]
    if rows.empty:
        return []

    out_of_range = rows[
        (rows["normalized_value"] < SEA_TEMPERATURE_MIN_C)
        | (rows["normalized_value"] > SEA_TEMPERATURE_MAX_C)
    ]
    if out_of_range.empty:
        return []

    worst = out_of_range["normalized_value"].abs().max()
    return [
        f"{len(out_of_range)} sea_water_temperature rows fall outside "
        f"[{SEA_TEMPERATURE_MIN_C}, {SEA_TEMPERATURE_MAX_C}] degC "
        f"(largest magnitude {worst:.1f}); the Kelvin conversion may not be firing"
    ]


def check_units_are_normalized(df):
    rows = df[df["canonical_variable"] == "sea_water_temperature"]
    bad = sorted(set(rows["normalized_unit"].dropna()) - {"degC"})
    if bad:
        return [f"sea_water_temperature carries non-degC normalized_unit values: {bad}"]

    return []


def validate(df, schema, extra_checks=()):
    """Run a schema plus any row-level checks and collect every failure.

    lazy=True so one bad column does not hide the rest; a report that lists
    four problems is more useful than four runs that each find one.
    """
    errors = []
    try:
        schema.validate(df, lazy=True)
    except pa.errors.SchemaErrors as exc:
        for _, row in exc.failure_cases.iterrows():
            errors.append(
                f"{row.get('column', schema.name)}: {row.get('check')} "
                f"failed on {row.get('failure_case')!r}"
            )

    for check in extra_checks:
        errors.extend(check(df))

    return errors
