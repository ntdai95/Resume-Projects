import pyarrow.dataset as ds
from fastapi import APIRouter

from app.core.settings import settings

router = APIRouter()

PROVENANCE_COLUMNS = [
    "dataset_id",
    "source_file",
    "source_variable",
    "canonical_variable",
    "provenance_transform",
]


@router.get("/provenance/{target_variable}")
def provenance(target_variable):
    p = settings.silver_harmonized_path
    if not p.exists():
        return {"rows": [], "message": "run spark harmonization first"}

    # Read through pyarrow rather than pd.read_parquet so the variable filter
    # and the column list are pushed into the scan. The Silver layer is 10.8M
    # rows across 12 columns; this endpoint needs 5 columns of one variable and
    # returns at most 50 distinct rows. Loading the whole frame to filter it in
    # pandas cost seconds and most of a gigabyte on every single request.
    dataset = ds.dataset(p, format="parquet")
    table = dataset.to_table(
        columns=PROVENANCE_COLUMNS,
        filter=ds.field("canonical_variable") == target_variable,
    )
    # group_by with no aggregates is Arrow's distinct: the answer is one row
    # per (file, variable, transform) combination, a handful at most.
    rows = table.group_by(PROVENANCE_COLUMNS).aggregate([]).to_pylist()[:50]

    return {"target_variable": target_variable, "rows": rows}
