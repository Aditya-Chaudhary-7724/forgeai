"""ASGI entry point: `uvicorn forgeai.api.main:app`."""

from forgeai.api.app import create_app

app = create_app()
