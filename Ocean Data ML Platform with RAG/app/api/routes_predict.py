import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.ml.model_registry import load_model_package

router = APIRouter(tags=["prediction"])


class PredictRequest(BaseModel):
    hour: int = Field(..., ge=0, le=23)
    dayofyear: int = Field(..., ge=1, le=366)
    lag_1: float
    lag_3: float
    lag_6: float


def _load_model_package():
    package = load_model_package()
    if package is None:
        raise HTTPException(status_code=404, detail="Model file not found. Run training first.")

    if not isinstance(package, dict) or "model" not in package:
        raise HTTPException(status_code=500, detail="Invalid model package format.")

    return package


@router.post("/predict")
def predict(payload: PredictRequest):
    package = _load_model_package()
    model = package["model"]
    feature_cols = package.get("feature_cols")
    if not feature_cols:
        raise HTTPException(status_code=500, detail="Model package missing feature columns.")

    input_values = {
        "hour": payload.hour,
        "dayofyear": payload.dayofyear,
        "lag_1": payload.lag_1,
        "lag_3": payload.lag_3,
        "lag_6": payload.lag_6,
    }

    row = {col: input_values.get(col, 0) for col in feature_cols}
    X = pd.DataFrame([row], columns=feature_cols)
    prediction = model.predict(X)[0]
    return {
        "prediction": float(prediction),
        "target": "sea_water_temperature",
        "unit": "degC",
        "features_used": feature_cols,
        "input": input_values,
        "model_metrics": package.get("metrics", {}),
    }
