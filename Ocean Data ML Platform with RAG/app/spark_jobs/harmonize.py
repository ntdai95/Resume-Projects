from pyspark.sql import functions as F


def harmonize_observations(df):
    """Canonicalize variable names and normalize temperature units.

    Canonicalization earns its place where two providers name the same
    measurement differently: ONC calls water temperature `Temperature` and
    NOAA calls it `TEMP_C`, and both have to collapse to one name before the
    series can be combined. Salinity is mapped for the same reason.

    The other three variables are deliberately left under their source names.
    Oxygen (`oxygen_corrected`), pressure (`Pressure_db`) and wind
    (`windspeed`) each come from a single provider, so there is no second
    spelling to reconcile and renaming them would assert a cross-provider
    mapping that has never been exercised. An earlier version mapped
    "oxygen" / "dissolved_o2" / "do" to `dissolved_oxygen`; none of those
    match `oxygen_corrected`, so the branch never fired on real data and the
    committed Silver layer has always read `oxygen_corrected`. It is removed
    rather than widened, so the code describes what actually happens.
    """
    canonical_var = (
        F.when(
            F.lower(F.col("source_variable")).isin(
                "temperature", "temp", "temp_c", "water_temp", "sea_temp"
            ),
            F.lit("sea_water_temperature"),
        )
        .when(
            F.lower(F.col("source_variable")).isin("salinity", "salt", "practical_salinity"),
            F.lit("sea_water_salinity"),
        )
        .otherwise(F.col("source_variable"))
    )
    is_temperature = canonical_var == "sea_water_temperature"
    is_kelvin = F.lower(F.col("units")) == "k"
    is_celsius = F.lower(F.col("units")).isin("c", "degc", "celsius")

    normalized_value = F.when(is_temperature & is_kelvin, F.col("value") - F.lit(273.15)).otherwise(
        F.col("value")
    )
    normalized_unit = F.when(is_temperature & (is_kelvin | is_celsius), F.lit("degC")).otherwise(
        F.col("units")
    )
    return (
        df.withColumn("canonical_variable", canonical_var)
        .withColumn("normalized_value", normalized_value)
        .withColumn("normalized_unit", normalized_unit)
        .withColumn("provenance_transform", F.lit("canonicalize_and_normalize"))
    )
