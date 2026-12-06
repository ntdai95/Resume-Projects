from app.core.settings import settings
from app.spark_jobs.harmonize import harmonize_observations
from app.spark_jobs.session import get_spark


def main():
    spark = get_spark("spark-harmonize")
    # Paths come from settings so DATA_DIR relocates this stage too.
    df = spark.read.parquet(str(settings.bronze_observations_path))
    out = harmonize_observations(df)
    # zstd, not Spark's default snappy: silver is the layer committed to git, so
    # it has to stay small. Same rows either way, 46% less on disk, and both
    # Spark and pyarrow read the codec straight out of the parquet footer.
    out.write.mode("overwrite").option("compression", "zstd").parquet(
        str(settings.silver_harmonized_path)
    )
    print("Wrote silver parquet")
    spark.stop()


if __name__ == "__main__":
    main()
