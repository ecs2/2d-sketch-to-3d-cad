import logging
import os
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.routing import APIRoute


logger = logging.getLogger(__name__)
MULTIPART_ALLOWANCE = 64 * 1024
FILE_READ_CHUNK = 64 * 1024


class UploadRoute(APIRoute):
    """Bound the stream before FastAPI creates multipart spool files."""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def limited(request: Request):
            ceiling = request.app.state.max_upload_bytes + MULTIPART_ALLOWANCE
            detail = "Multipart request exceeds the configured body limit"
            length = request.headers.get("content-length")
            if length is not None:
                try:
                    declared = int(length)
                except ValueError:
                    raise HTTPException(400, "Invalid Content-Length") from None
                if declared > ceiling:
                    raise HTTPException(413, detail)
            received = 0

            async def receive():
                nonlocal received
                message = await request.receive()
                received += len(message.get("body", b""))
                if received > ceiling:
                    raise HTTPException(413, detail)
                return message

            return await handle(Request(request.scope, receive))

        return limited


router = APIRouter(route_class=UploadRoute)


def check_jpeg_dimensions(data: bytearray, max_pixels: int) -> None:
    # JPEG marker lengths include the two length bytes. Skip metadata by
    # length so thumbnail JPEGs inside APP segments cannot supply dimensions.
    offset = 2
    while offset < len(data) and data[offset] == 0xFF:
        while offset < len(data) and data[offset] == 0xFF:
            offset += 1
        if offset + 3 > len(data):
            break
        marker = data[offset]
        offset += 1
        if marker in (0xDA, 0xD9):  # scan data or end before a frame header
            break
        if marker == 0x01:  # standalone TEM marker
            continue
        if marker < 0xC0 or 0xD0 <= marker <= 0xD8:
            break
        length = int.from_bytes(data[offset:offset + 2], "big")
        if length < 2 or offset + length > len(data):
            break
        # Start-of-frame markers exclude DHT, JPG extension, and DAC.
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if length < 8:
                break
            height = int.from_bytes(data[offset + 3:offset + 5], "big")
            width = int.from_bytes(data[offset + 5:offset + 7], "big")
            if not width or not height:
                break
            if width * height > max_pixels:
                raise HTTPException(413, "JPEG exceeds the configured pixel limit")
            return
        offset += length
    raise HTTPException(422, "Invalid or missing JPEG frame dimensions")


def publish_image(storage: Path, image_id: str, data: bytearray) -> None:
    storage.mkdir(parents=True, exist_ok=True)
    staging = storage / f".{image_id}.part"
    output = staging.open("xb")
    try:
        with output:
            output.write(data)
        # Create the final entry atomically and fail if it already exists.
        os.link(staging, storage / f"{image_id}.jpg")
    finally:
        try:
            staging.unlink()
        except OSError:
            logger.exception("Could not remove staging file %s", staging)


@router.post("/images", status_code=201)
def receive_image(request: Request, file: UploadFile):
    limit = request.app.state.max_upload_bytes
    if file.size is not None and file.size > limit:
        raise HTTPException(413, "JPEG exceeds the configured byte limit")
    data = bytearray()
    while chunk := file.file.read(min(FILE_READ_CHUNK, limit - len(data) + 1)):
        if len(data) + len(chunk) > limit:
            raise HTTPException(413, "JPEG exceeds the configured byte limit")
        data.extend(chunk)
    if not data:
        raise HTTPException(400, "The uploaded file is empty")
    if not data.startswith(b"\xff\xd8\xff"):
        raise HTTPException(415, "Expected JPEG content")
    check_jpeg_dimensions(data, request.app.state.max_image_pixels)
    try:
        image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    except cv2.error:
        image = None
    if image is None:
        raise HTTPException(422, "OpenCV could not decode the JPEG")

    image_id = uuid4().hex
    try:
        publish_image(request.app.state.image_dir, image_id, data)
    except OSError:
        logger.exception("Could not store image %s", image_id)
        raise HTTPException(500, "Could not store image on the laptop") from None
    return {"image_id": image_id, "byte_count": len(data)}
