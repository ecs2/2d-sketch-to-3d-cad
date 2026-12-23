# Send a sketch JPEG over the hotspot

Connect both devices to the same hotspot. On the Windows laptop, start the receiver from the repository root in PowerShell.

```powershell
.\.venv\Scripts\python.exe -B -m uvicorn src.main:app --host 172.20.10.2 --port 8000
```

Configure limits on the laptop before starting the receiver.

| Setting | Default | What it controls |
|---|---|---|
| `ECS2_MAX_UPLOAD_BYTES` | 5 MiB (5242880 bytes) | Maximum JPEG file size. The entire multipart body also has a ceiling of this value plus 64 KiB for form headers and boundaries, enforced as data arrives. |
| `ECS2_MAX_IMAGE_PIXELS` | 24000000 | Maximum width × height, checked from the JPEG frame header before OpenCV decodes the image. A 6000 × 4000 sketch photograph fits at the default limit. |
| `ECS2_IMAGE_DIR` | `~/ecs2-data/images` | Destination on the laptop. Choose a writable directory outside `src/` on a filesystem supporting hard links, such as local NTFS. |

Both numeric settings accept positive integers. For example, use `$env:ECS2_MAX_IMAGE_PIXELS = "12000000"` in the receiver's PowerShell session for a 12-megapixel limit.

## Capture a sketch on the Pi

Copy `hardware/raspberry_pi/capture_image.sh` to `/home/pi/ecs2/scripts/capture_image.sh`. For uploads, copy `hardware/raspberry_pi/upload_image.sh` alongside it. Keep Unix (LF) line endings when copying shell scripts from Windows. A full repository clone on the Pi is optional.

Once a camera is connected, use `rpicam-still --list-cameras` to check detection. Capture locally with the first command, or capture and then upload with the second:

```sh
sh ~/ecs2/scripts/capture_image.sh
sh ~/ecs2/scripts/capture_image.sh --upload
```

Local capture requires `rpicam-still` and works offline. It saves a full-resolution 3280 × 2464 JPEG by default, with preview disabled. Set `ECS2_CAPTURE_WIDTH` and `ECS2_CAPTURE_HEIGHT` to positive integers to change resolution. Set `ECS2_CAPTURE_DIR` to change the default `/home/pi/ecs2/captures/` directory. Choose a writable filesystem supporting hard links, such as the Pi's usual ext4 data partition. The script prints the unique path after publishing a non-empty capture.

```sh
ECS2_CAPTURE_WIDTH=1640 ECS2_CAPTURE_HEIGHT=1232 sh ~/ecs2/scripts/capture_image.sh
```

Upload mode requires curl and uses the sender's existing server URL setting. If upload fails, the JPEG stays on the Pi. Retry with `sh ~/ecs2/scripts/upload_image.sh "/path/printed/by/capture.jpg"`. A full-resolution photo fits the default pixel limit, but the compressed file must also fit the laptop's byte limit.

## Upload an existing JPEG

With the sender script and curl available, run these commands on the Pi:

```sh
curl --fail --connect-timeout 5 --max-time 10 http://172.20.10.2:8000/health
sh ~/ecs2/scripts/upload_image.sh ~/ecs2/captures/ecs2-transfer-test.jpg
```

If the laptop address changes, bind the receiver to its new hotspot IP and supply its base URL on the Pi, for example:

```sh
ECS2_SERVER_URL=http://192.168.1.20:8000 sh ~/ecs2/scripts/upload_image.sh ~/ecs2/captures/ecs2-transfer-test.jpg
```

Health returns `{"status":"ok"}`. A successful upload prints the receiver's JSON acknowledgement with `image_id` and `byte_count`. Use the ID to locate the JPEG on the laptop. To check byte-for-byte transfer, compare `sha256sum ~/ecs2/captures/ecs2-transfer-test.jpg` on the Pi with PowerShell's `Get-FileHash` on the saved laptop file.

The receiver accepts multipart field `file` at `POST /images`. Empty files return HTTP 400. Exceeding the request, file, or pixel limit returns 413 with the reason. Non-JPEG content returns 415 and an invalid JPEG frame or failed decode returns 422.

`/health` confirms the HTTP service is reachable. A 201 upload receipt confirms the receiver stored the file as `<image_id>.jpg`. If health times out, check the current laptop IP, receiver binding, and inbound access to TCP port 8000 on the hotspot. If an upload reports a storage error, check the laptop receiver console, free disk space, directory permissions, and filesystem hard-link support. Downstream tools should read only published `.jpg` files. A `.part` file is temporary and may remain after a process interruption. This receiver is intended for the local project network.
