import os
from pathlib import Path

from fastapi import FastAPI

from src.acquisition.upload import router


def create_app() -> FastAPI:
    source_dir = Path(__file__).resolve().parent
    default_dir = Path.home() / "ecs2-data" / "images"
    storage = Path(os.environ.get("ECS2_IMAGE_DIR", default_dir)).expanduser().resolve()
    if storage.is_relative_to(source_dir):
        raise ValueError("ECS2_IMAGE_DIR must be outside src/")

    try:
        max_bytes = int(os.environ.get("ECS2_MAX_UPLOAD_BYTES", 5 * 1024 * 1024))
    except ValueError as exc:
        raise ValueError("ECS2_MAX_UPLOAD_BYTES must be a positive integer") from exc
    if max_bytes < 1:
        raise ValueError("ECS2_MAX_UPLOAD_BYTES must be a positive integer")
    try:
        max_pixels = int(os.environ.get("ECS2_MAX_IMAGE_PIXELS", 24_000_000))
    except ValueError as exc:
        raise ValueError("ECS2_MAX_IMAGE_PIXELS must be a positive integer") from exc
    if max_pixels < 1:
        raise ValueError("ECS2_MAX_IMAGE_PIXELS must be a positive integer")

    app = FastAPI(title="ECS2 Sketch Receiver")
    app.state.image_dir = storage
    app.state.max_upload_bytes = max_bytes
    app.state.max_image_pixels = max_pixels
    app.include_router(router)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()
