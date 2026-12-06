import json

from fastapi import APIRouter

from app.core.settings import settings
from app.ml.model_registry import load_model_package

router = APIRouter()


@router.get("/metrics")
def metrics():
    baseline_metrics = {}
    tuned_metrics = {}
    rag_metrics = {}
    if settings.metrics_report_path.exists():
        baseline_metrics = json.loads(settings.metrics_report_path.read_text())

    tuned_path = settings.artifacts_dir / "models" / "temperature_forecaster_tuned.joblib"
    if tuned_path.exists():
        # Through the registry so the cached package is reused. This endpoint
        # only wants the metrics dict, and it was deserializing 9.3 MB of
        # XGBoost booster on every call to read it.
        tuned_metrics = (load_model_package(tuned_path) or {}).get("metrics", {})

    if settings.rag_eval_report_path.exists():
        rag_metrics = json.loads(settings.rag_eval_report_path.read_text())

    if not baseline_metrics and not tuned_metrics and not rag_metrics:
        return {"message": "No metrics found. Run evaluation scripts first."}

    return {
        "forecasting": {"baseline": baseline_metrics, "tuned": tuned_metrics},
        "retrieval": rag_metrics,
    }
