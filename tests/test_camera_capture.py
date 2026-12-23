import os
from pathlib import Path
import shutil
import subprocess

import cv2
import numpy as np
import pytest


CAPTURE_SCRIPT = Path(__file__).resolve().parents[1] / "hardware/raspberry_pi/capture_image.sh"
CAMERA = """#!/bin/sh
set -eu
printf '%s\\n' "$@" > camera.args
while [ "$1" != --output ]; do shift; done
output=$2
case "${CAMERA_MODE:-success}" in
    unavailable) echo 'No cameras available' >&2; exit 1 ;;
    partial) printf 'partial' > "$output"; echo 'Capture interrupted' >&2; exit 1 ;;
    empty) : > "$output" ;;
    missing) rm "$output" ;;
    collision)
        name=${output##*/.}
        printf 'previous capture' > "${output%/*}/$name.jpg"
        cp fixture.jpg "$output" ;;
    success) cp fixture.jpg "$output" ;;
esac
"""
SENDER = """#!/bin/sh
set -eu
[ "$#" -eq 1 ] && [ -s "$1" ] || exit 2
printf '%s\\n' "$1" >> sender.args
exit "${SENDER_STATUS:-0}"
"""


@pytest.fixture
def capture(tmp_path):
    if os.name == "nt":
        git = Path(shutil.which("git")).resolve()
        shell = git.parents[1] / "bin/sh.exe"
    else:
        shell = "/bin/sh"
    scripts = tmp_path / "deployed scripts"
    scripts.mkdir()
    shutil.copyfile(CAPTURE_SCRIPT, scripts / "capture_image.sh")
    (scripts / "upload_image.sh").write_bytes(SENDER.encode())
    tools = tmp_path / "mock-bin"
    tools.mkdir()
    camera = tools / "rpicam-still"
    camera.write_bytes(CAMERA.encode())
    camera.chmod(0o755)
    ok, jpeg = cv2.imencode(".jpg", np.zeros((12, 8, 3), dtype=np.uint8))
    assert ok
    (tmp_path / "fixture.jpg").write_bytes(jpeg.tobytes())

    def run(*args, missing_camera=False, **settings):
        env = os.environ.copy()
        for key in ("ECS2_CAPTURE_WIDTH", "ECS2_CAPTURE_HEIGHT", "CAMERA_MODE", "SENDER_STATUS"):
            env.pop(key, None)
        env["ECS2_CAPTURE_DIR"] = "captures"
        env.update(settings)
        # An isolated empty PATH also works on hosts that have a real camera tool.
        path = 'PATH=./no-tools' if missing_camera else 'PATH="./mock-bin:/usr/bin:/bin:$PATH"'
        return subprocess.run(
            [shell, "-c", path + '; export PATH; exec /bin/sh "$@"',
             "capture-test", "deployed scripts/capture_image.sh", *args],
            env=env, cwd=tmp_path, capture_output=True, text=True, timeout=15,
        )

    return run


def test_repeated_local_capture(capture, tmp_path):
    (tmp_path / "deployed scripts/upload_image.sh").unlink()
    for _ in range(2):
        result = capture()
        assert result.returncode == 0, result.stderr
    images = list((tmp_path / "captures").iterdir())
    assert len(images) == 2
    assert all(p.suffix == ".jpg" and p.read_bytes() == (tmp_path / "fixture.jpg").read_bytes()
               for p in images)
    args = (tmp_path / "camera.args").read_text().splitlines()
    assert args[args.index("--width") + 1] == "3280"
    assert args[args.index("--height") + 1] == "2464"
    assert args[args.index("--encoding") + 1] == "jpg"
    assert "--nopreview" in args
    assert not (tmp_path / "sender.args").exists()


def test_custom_capture(capture, tmp_path):
    result = capture(ECS2_CAPTURE_DIR="sketch photos", ECS2_CAPTURE_WIDTH="1640",
                     ECS2_CAPTURE_HEIGHT="1232")
    assert result.returncode == 0, result.stderr
    image, = (tmp_path / "sketch photos").iterdir()
    assert result.stdout.strip().endswith("/sketch photos/" + image.name)
    args = (tmp_path / "camera.args").read_text().splitlines()
    assert args[args.index("--width") + 1] == "1640"
    assert args[args.index("--height") + 1] == "1232"


def test_missing_camera_command(capture, tmp_path):
    result = capture("--upload", missing_camera=True)
    assert result.returncode != 0
    assert "requires rpicam-still" in result.stderr
    assert not (tmp_path / "captures").exists()
    assert not (tmp_path / "sender.args").exists()


@pytest.mark.parametrize(("mode", "message"), [
    ("unavailable", "No cameras available"), ("partial", "Capture interrupted"),
    ("empty", "no image data"), ("missing", "no image data"),
])
def test_camera_failure(capture, tmp_path, mode, message):
    result = capture("--upload", CAMERA_MODE=mode)
    assert result.returncode != 0
    assert message in result.stderr
    assert list((tmp_path / "captures").iterdir()) == []
    assert not (tmp_path / "sender.args").exists()


def test_name_collision(capture, tmp_path):
    result = capture("--upload", CAMERA_MODE="collision")
    assert result.returncode != 0
    previous, = (tmp_path / "captures").iterdir()
    assert previous.suffix == ".jpg"
    assert previous.read_bytes() == b"previous capture"
    assert not (tmp_path / "sender.args").exists()


@pytest.mark.parametrize("sender_status", ["0", "1"])
def test_optional_upload(capture, tmp_path, sender_status):
    result = capture("--upload", ECS2_CAPTURE_DIR="sketch photos", SENDER_STATUS=sender_status)
    image, = (tmp_path / "sketch photos").iterdir()
    assert image.read_bytes() == (tmp_path / "fixture.jpg").read_bytes()
    sent_path, = (tmp_path / "sender.args").read_text().splitlines()
    assert sent_path.endswith("/sketch photos/" + image.name)
    assert f"Saved JPEG: {sent_path}" in result.stdout
    if sender_status == "0":
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode != 0
        assert f"retained for retry: {sent_path}" in result.stderr


@pytest.mark.parametrize("args", [("--unknown",), ("--upload", "extra")])
def test_invalid_arguments(capture, tmp_path, args):
    result = capture(*args)
    assert result.returncode == 2
    assert "Usage:" in result.stderr
    assert not (tmp_path / "camera.args").exists()


@pytest.mark.parametrize(("setting", "value"), [
    ("ECS2_CAPTURE_WIDTH", "00"), ("ECS2_CAPTURE_WIDTH", ""),
    ("ECS2_CAPTURE_HEIGHT", "-1"), ("ECS2_CAPTURE_HEIGHT", "12.5"),
])
def test_invalid_dimensions(capture, tmp_path, setting, value):
    result = capture(**{setting: value})
    assert result.returncode == 2
    assert "positive integers" in result.stderr
    assert not (tmp_path / "camera.args").exists()
