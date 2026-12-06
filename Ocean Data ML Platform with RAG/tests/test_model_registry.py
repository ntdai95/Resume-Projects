import joblib

from app.ml import model_registry


def write_package(path, tag):
    joblib.dump({"model": tag, "feature_cols": ["hour"], "metrics": {"mae": 1.0}}, path)
    return path


def test_missing_model_returns_none(tmp_path):
    assert model_registry.load_model_package(tmp_path / "absent.joblib") is None


def test_repeated_loads_reuse_the_same_object(tmp_path):
    model_registry._load.cache_clear()
    p = write_package(tmp_path / "m.joblib", "first")

    first = model_registry.load_model_package(p)
    second = model_registry.load_model_package(p)

    # Identity, not equality: a fresh joblib.load would return a new dict, so
    # this is what proves /predict stopped re-reading 9.3 MB per request.
    assert first is second


def test_retraining_invalidates_the_cache(tmp_path):
    model_registry._load.cache_clear()
    p = write_package(tmp_path / "m.joblib", "first")
    assert model_registry.load_model_package(p)["model"] == "first"

    # Same path, new contents and a new mtime, which is the cache key.
    import os
    import time

    time.sleep(0.01)
    write_package(p, "retrained")
    os.utime(p, None)

    assert model_registry.load_model_package(p)["model"] == "retrained"


def test_tuned_model_wins_when_both_exist(tmp_path, monkeypatch):
    models = tmp_path / "models"
    models.mkdir()
    write_package(models / "temperature_forecaster.joblib", "baseline")
    write_package(models / "temperature_forecaster_tuned.joblib", "tuned")

    monkeypatch.setattr(model_registry.settings, "artifacts_dir", tmp_path)
    monkeypatch.setattr(
        model_registry.settings, "model_path", models / "temperature_forecaster.joblib"
    )

    assert model_registry.resolve_model_path().name == "temperature_forecaster_tuned.joblib"
