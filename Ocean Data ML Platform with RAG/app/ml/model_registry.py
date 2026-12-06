from functools import lru_cache
from pathlib import Path

import joblib

from app.core.settings import settings


def resolve_model_path():
    tuned_path = settings.artifacts_dir / "models" / "temperature_forecaster_tuned.joblib"
    return tuned_path if tuned_path.exists() else Path(settings.model_path)


# Keyed on modification time as well as path, so retraining invalidates the
# entry on its own and a long-running server picks the new model up without a
# restart. maxsize covers the baseline and tuned packages with room spare.
@lru_cache(maxsize=4)
def _load(path_str, mtime_ns):
    return joblib.load(path_str)


def load_model_package(path=None):
    """Return the deserialized model package, or None if it is not on disk.

    The package is a 9.3 MB joblib file and deserializing it takes about a
    second. /predict and /metrics both used to do that on every request, so a
    burst of 50 predictions spent the better part of a minute reading the same
    bytes off disk.
    """
    model_path = Path(path) if path else resolve_model_path()
    if not model_path.exists():
        return None

    return _load(str(model_path), model_path.stat().st_mtime_ns)
