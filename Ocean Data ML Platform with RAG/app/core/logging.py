import logging
import os

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s | %(message)s"


def configure_logging():
    """Attach a formatter to the root logger once, at service startup.

    force=True because uvicorn installs its own handlers before the app's
    lifespan runs; without it the application records inherit uvicorn's format
    and the two halves of the log read differently.
    """
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format=LOG_FORMAT,
        force=True,
    )


def get_logger(name):
    return logging.getLogger(name)
