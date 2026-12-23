from http.client import HTTPConnection
import json
from pathlib import Path
import re
import socket
import sys
from threading import Thread

import cv2
import numpy as np
import pytest
import uvicorn

from src.main import create_app
from src.acquisition import upload


@pytest.fixture
def receiver(tmp_path, monkeypatch, request):
    storage = tmp_path / "received"
    monkeypatch.setenv("ECS2_IMAGE_DIR", str(storage))
    monkeypatch.setenv("ECS2_MAX_UPLOAD_BYTES", str(getattr(request, "param", 1024)))
    monkeypatch.setenv("ECS2_MAX_IMAGE_PIXELS", "96")
    config = uvicorn.Config(create_app(), log_level="error", access_log=False)
    server = uvicorn.Server(config)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        client = HTTPConnection(*listener.getsockname(), timeout=5)
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            yield client, storage
        finally:
            client.close()
            server.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive()


def post_image(client, data):
    body = (
        b'--ecs2-boundary\r\nContent-Disposition: form-data; name="file"; '
        b'filename="../client-name.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'
        + data + b"\r\n--ecs2-boundary--\r\n"
    )
    headers = {"Content-Type": "multipart/form-data; boundary=ecs2-boundary"}
    client.request("POST", "/images", body, headers)
    response = client.getresponse()
    return response.status, json.loads(response.read())


def test_health(receiver):
    client, storage = receiver
    client.request("GET", "/health")
    response = client.getresponse()
    assert response.status == 200
    assert json.loads(response.read()) == {"status": "ok"}
    assert not storage.exists()


def test_valid_jpeg_preserves_bytes_and_decodes(receiver):
    client, storage = receiver
    image = np.full((12, 8, 3), 127, dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", image)
    assert ok
    original = encoded.tobytes()
    ids = set()
    for _ in range(2):
        status, result = post_image(client, original)
        assert status == 201
        assert result["byte_count"] == len(original)
        image_id = result["image_id"]
        assert re.fullmatch(r"[0-9a-f]{32}", image_id)
        ids.add(image_id)
        saved = (storage / f"{image_id}.jpg").read_bytes()
        assert saved == original
        decoded = cv2.imdecode(np.frombuffer(saved, dtype=np.uint8), cv2.IMREAD_COLOR)
        assert decoded.shape == image.shape
    assert len(ids) == 2
    assert not (storage.parent / "client-name.jpg").exists()


@pytest.mark.parametrize(("data", "expected"), [
    (b"not an image", 415),
    (b"\xff\xd8\xffbroken", 422),
    (b"", 400),
    (b"x" * 1025, 413),
])
def test_rejected_upload_saves_nothing(receiver, data, expected):
    client, storage = receiver
    status, result = post_image(client, data)
    assert status == expected
    assert result["detail"]
    assert not storage.exists()


def make_jpeg(height=12, width=8, progressive=False):
    image = np.zeros((height, width, 3), dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_PROGRESSIVE, int(progressive)])
    assert ok
    return encoded.tobytes()


@pytest.mark.parametrize("receiver", [1024, sys.maxsize + 1], indirect=True,
                         ids=["ordinary-limit", "extreme-limit"])
def test_valid_chunked_upload(receiver):
    client, storage = receiver
    jpeg = make_jpeg()
    parts = (
        b'--ecs2\r\nContent-Disposition: form-data; name="file"; filename="x.jpg"\r\n'
        b'Content-Type: image/jpeg\r\n\r\n',
        jpeg[:100],
        jpeg[100:],
        b"\r\n--ecs2--\r\n",
    )
    headers = {"Content-Type": "multipart/form-data; boundary=ecs2",
               "Transfer-Encoding": "chunked"}
    client.request("POST", "/images", iter(parts), headers, encode_chunked=True)
    response = client.getresponse()
    result = json.loads(response.read())
    assert response.status == 201
    assert result["byte_count"] == len(jpeg)
    image_id = result["image_id"]
    assert re.fullmatch(r"[0-9a-f]{32}", image_id)
    saved = (storage / f"{image_id}.jpg").read_bytes()
    assert saved == jpeg
    decoded = cv2.imdecode(np.frombuffer(saved, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None
    assert decoded.shape == (12, 8, 3)


@pytest.mark.parametrize("chunked", [False, True], ids=["declared-length", "chunked"])
def test_rejects_body_before_request_finishes(receiver, chunked):
    client, storage = receiver
    client.putrequest("POST", "/images")
    client.putheader("Content-Type", "multipart/form-data; boundary=ecs2")
    ceiling = 1024 + upload.MULTIPART_ALLOWANCE
    if chunked:
        client.putheader("Transfer-Encoding", "chunked")
    else:
        client.putheader("Content-Length", str(ceiling + 1))
    client.endheaders()
    if chunked:
        prefix = b'--ecs2\r\nContent-Disposition: form-data; name="file"; filename="x.jpg"\r\n\r\n'
        for chunk in (prefix, bytes(ceiling + 1 - len(prefix))):
            client.send(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
    # Withhold the declared body or final zero chunk. A late check would time out.
    response = client.getresponse()
    assert response.status == 413
    assert "body limit" in json.loads(response.read())["detail"]
    assert not storage.exists()


@pytest.mark.parametrize("progressive", [False, True], ids=["baseline", "progressive"])
def test_valid_image_at_file_and_pixel_limits(receiver, progressive):
    client, storage = receiver
    jpeg = make_jpeg(progressive=progressive)
    # A legal JPEG comment grows the file to exactly the configured limit.
    padding = 1024 - len(jpeg) - 4
    assert padding >= 0
    comment = b"\xff\xfe" + (padding + 2).to_bytes(2, "big") + bytes(padding)
    data = jpeg[:2] + comment + jpeg[2:]
    status, result = post_image(client, data)
    assert status == 201
    assert result["byte_count"] == 1024
    assert (storage / f"{result['image_id']}.jpg").read_bytes() == data


def test_excess_pixels_rejected_before_decode(receiver, monkeypatch):
    client, storage = receiver
    data = make_jpeg(height=13)

    def unexpected_decode(*args):
        raise AssertionError("Over-budget image reached OpenCV")

    monkeypatch.setattr(cv2, "imdecode", unexpected_decode)
    status, result = post_image(client, data)
    assert status == 413
    assert "pixel limit" in result["detail"]
    assert not storage.exists()


def test_open_cv_still_validates_after_dimension_check(receiver):
    client, storage = receiver
    jpeg = make_jpeg()
    status, result = post_image(client, jpeg[:jpeg.index(b"\xff\xda")])
    assert status == 422
    assert "decode" in result["detail"]
    assert not storage.exists()


def test_atomic_publication(receiver, monkeypatch):
    client, storage = receiver
    data = make_jpeg()
    observed = []
    link = upload.os.link

    def observe_link(staged, final):
        assert staged.parent == final.parent == storage
        assert staged.suffix == ".part"
        assert list(storage.glob("*.jpg")) == []
        assert staged.read_bytes() == data
        link(staged, final)
        assert final.read_bytes() == data
        observed.append(final)

    monkeypatch.setattr(upload.os, "link", observe_link)
    status, result = post_image(client, data)
    assert status == 201
    assert observed == list(storage.iterdir()) == [storage / f"{result['image_id']}.jpg"]


def test_partial_write_failure_cleans_staging(receiver, monkeypatch):
    client, storage = receiver
    original_open = Path.open
    written = []

    class FailingWriter:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.stream.close()

        def write(self, data):
            written.append(self.stream.write(data[:10]))
            self.stream.flush()
            assert list(storage.glob("*.jpg")) == []
            raise OSError("simulated disk full")

    def open_file(path, *args, **kwargs):
        stream = original_open(path, *args, **kwargs)
        return FailingWriter(stream) if path.suffix == ".part" else stream

    monkeypatch.setattr(Path, "open", open_file)
    status, result = post_image(client, make_jpeg())
    assert status == 500
    assert "store image" in result["detail"]
    assert written == [10]
    assert list(storage.iterdir()) == []


def test_publish_collision_preserves_existing_file(receiver, monkeypatch):
    client, storage = receiver
    image_id = upload.uuid4()
    storage.mkdir()
    existing = storage / f"{image_id.hex}.jpg"
    existing.write_bytes(b"existing content")
    monkeypatch.setattr(upload, "uuid4", lambda: image_id)
    status, _ = post_image(client, make_jpeg())
    assert status == 500
    assert list(storage.iterdir()) == [existing]
    assert existing.read_bytes() == b"existing content"
