import json
import sys

import pyarrow.dataset as ds

from app.core.settings import settings
from app.validation.contracts import (
    BRONZE_SCHEMA,
    GOLD_SCHEMA,
    SILVER_SCHEMA,
    check_temperature_is_celsius,
    check_units_are_normalized,
    validate,
)

LAYERS = [
    ("bronze", settings.bronze_observations_path, BRONZE_SCHEMA, ()),
    (
        "silver",
        settings.silver_harmonized_path,
        SILVER_SCHEMA,
        (check_temperature_is_celsius, check_units_are_normalized),
    ),
    ("gold", settings.gold_features_path, GOLD_SCHEMA, ()),
]


def read_layer(path, columns):
    # Only the columns a contract mentions, so validating Silver does not pull
    # 10.8M rows across all 12 columns into memory.
    return ds.dataset(path, format="parquet").to_table(columns=columns).to_pandas()


def main():
    report = {}
    failed = False

    for name, path, schema, extra in LAYERS:
        if not path.exists():
            print(f"{name:7} skipped, not built yet ({path})")
            report[name] = {"status": "skipped", "path": str(path)}
            continue

        df = read_layer(path, list(schema.columns))
        errors = validate(df, schema, extra)
        status = "pass" if not errors else "fail"
        failed = failed or bool(errors)

        print(f"{name:7} {status:4} {len(df):>10,} rows")
        for err in errors:
            print(f"        - {err}")

        report[name] = {
            "status": status,
            "rows": int(len(df)),
            "path": str(path),
            "errors": errors,
        }

    out = settings.artifacts_dir / "reports" / "data_contracts.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nWrote {out}")

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    sys.exit(main())
