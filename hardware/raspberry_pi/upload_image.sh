#!/bin/sh
set -u

if [ "$#" -ne 1 ]; then
    echo "Usage: sh upload_image.sh IMAGE_PATH" >&2
    exit 2
fi
if ! command -v curl >/dev/null 2>&1; then
    echo "Upload requires curl on this Pi." >&2
    exit 1
fi
if [ ! -f "$1" ] || [ ! -r "$1" ]; then
    echo "Cannot read image file: $1" >&2
    exit 1
fi

server=${ECS2_SERVER_URL:-http://172.20.10.2:8000}
url=${server%/}/images
# Read from stdin so curl never interprets the local path as form syntax.
if ! reply=$(curl --silent --show-error --connect-timeout 5 --max-time 30 \
    --form 'file=@-;filename=sketch.jpg;type=image/jpeg' \
    --write-out '\n%{http_code}' -- "$url" < "$1"); then
    echo "Transfer to $url failed. Check the receiver and hotspot connection." >&2
    exit 1
fi
newline='
'
status=${reply##*"$newline"}
body=${reply%"$newline"*}
if [ "$status" != 201 ]; then
    echo "Upload failed (HTTP $status): $body" >&2
    exit 1
fi
printf 'Upload succeeded: %s\n' "$body"
