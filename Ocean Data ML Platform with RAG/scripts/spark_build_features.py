from app.core.settings import settings
from app.spark_jobs.features import build_temperature_features
from app.spark_jobs.session import get_spark


def main():
    spark = get_spark("spark-build-features")
    # Paths come from settings, not string literals, so DATA_DIR relocates this
    # stage like it does the rest. Hardcoding them here is what made
    # DATA_DIR=data/sample silently read the full Silver layer instead.
    df = spark.read.parquet(str(settings.silver_harmonized_path))
    feat = build_temperature_features(df)
    if "time_ts" in feat.columns:
        feat = feat.orderBy("dataset_id", "time_ts")

    feat.write.mode("overwrite").parquet(str(settings.gold_features_path))
    print("Wrote gold features")
    spark.stop()


if __name__ == "__main__":
    main()
