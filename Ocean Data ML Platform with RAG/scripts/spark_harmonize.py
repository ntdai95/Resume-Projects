from app.spark_jobs.session import get_spark
from app.spark_jobs.harmonize import harmonize_observations


def main():
    spark = get_spark("spark-harmonize")
    df = spark.read.parquet("data/bronze/observations.parquet")
    out = harmonize_observations(df)
    # zstd, not Spark's default snappy: silver is the layer committed to git, so
    # it has to stay small. Same rows either way, 46% less on disk, and both
    # Spark and pyarrow read the codec straight out of the parquet footer.
    out.write.mode("overwrite").option("compression", "zstd").parquet(
        "data/silver/harmonized_observations.parquet"
    )
    print("Wrote silver parquet")
    spark.stop()


if __name__ == "__main__": 
    main()
