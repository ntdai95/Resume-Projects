import argparse
import subprocess
import sys

from app.core.settings import settings

# Reads the raw NetCDF, so these only run where the source files exist. Two of
# the six are withdrawn upstream, which is why data/silver is committed and
# why ingestion is not part of the default run.
INGEST_STEPS = [
    ("Extract manifest", [sys.executable, "-m", "scripts.extract_manifest"]),
    ("Spark harmonize", [sys.executable, "-m", "scripts.spark_harmonize"]),
]

# Everything downstream of harmonization. Runs from the committed Silver
# layer, so a fresh clone can execute all of it.
STEPS = [
    ("Validate data contracts", [sys.executable, "-m", "scripts.validate_data"]),
    ("Build Spark features", [sys.executable, "-m", "scripts.spark_build_features"]),
    ("Train baseline model", [sys.executable, "-m", "scripts.train_baseline_model"]),
    ("Evaluate baseline model", [sys.executable, "-m", "scripts.evaluate_model"]),
    ("Hyperparameter search", [sys.executable, "-m", "scripts.hyperparameter_search"]),
    ("Build vector index", [sys.executable, "-m", "scripts.build_index"]),
    ("Run retrieval benchmark", [sys.executable, "-m", "scripts.run_rag_benchmark"]),
]


def main():
    parser = argparse.ArgumentParser(description="Run the Ocean pipeline end to end.")
    parser.add_argument(
        "--from-raw",
        action="store_true",
        help="Also run manifest extraction and harmonization, which need the raw NetCDF files.",
    )
    args = parser.parse_args()

    if args.from_raw and not settings.raw_dir.exists():
        raise SystemExit(f"--from-raw needs the raw NetCDF under {settings.raw_dir}")

    for name, cmd in (INGEST_STEPS + STEPS) if args.from_raw else STEPS:
        print(f"\n=== {name} ===")
        print(" ".join(cmd))
        result = subprocess.run(cmd, check=False)
        if result.returncode != 0:
            raise SystemExit(f"Step failed: {name}")

    print("\nPipeline completed successfully.")


if __name__ == "__main__":
    main()
