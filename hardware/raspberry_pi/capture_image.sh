#!/bin/sh
set -eu

if [ "$#" -gt 1 ] || { [ "$#" -eq 1 ] && [ "$1" != "--upload" ]; }; then
    echo "Usage: sh capture_image.sh [--upload]" >&2
    exit 2
fi

positive_integer() {
    case "$1" in
        ''|*[!0-9]*) return 1 ;;
        *[1-9]*) return 0 ;;
        *) return 1 ;;
    esac
}

width=${ECS2_CAPTURE_WIDTH-3280}
height=${ECS2_CAPTURE_HEIGHT-2464}
if ! positive_integer "$width" || ! positive_integer "$height"; then
    echo "ECS2_CAPTURE_WIDTH and ECS2_CAPTURE_HEIGHT must be positive integers." >&2
    exit 2
fi
if ! command -v rpicam-still >/dev/null 2>&1; then
    echo "Capture requires rpicam-still on the Pi." >&2
    exit 1
fi

dir=${ECS2_CAPTURE_DIR:-/home/pi/ecs2/captures}
case "$dir" in
    /*) ;;
    *) dir=$PWD/$dir ;;
esac
mkdir -p "$dir"
temp=$(mktemp "$dir/.sketch-XXXXXXXXXX")
trap 'rm -f "$temp"' 0
trap 'exit 1' HUP INT TERM
if ! rpicam-still --nopreview --encoding jpg --width "$width" --height "$height" --output "$temp"; then
    echo "Capture failed. Check the camera connection and the rpicam-still diagnostics above." >&2
    exit 1
fi
if [ ! -f "$temp" ] || [ ! -s "$temp" ]; then
    echo "Camera produced no image data." >&2
    exit 1
fi

# Publish the completed file without replacing an existing capture.
filename=${temp##*/.}
image=$dir/$filename.jpg
link "$temp" "$image"
rm -f "$temp"
trap - 0 HUP INT TERM
printf 'Saved JPEG: %s\n' "$image"

if [ "$#" -eq 1 ]; then
    sender=$(dirname "$0")/upload_image.sh
    if ! sh "$sender" "$image"; then
        printf 'Upload failed. JPEG retained for retry: %s\n' "$image" >&2
        exit 1
    fi
fi
