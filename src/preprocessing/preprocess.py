
import cv2
import os
import json

def save_features_json(features, image_width, image_height, output_path):
    """Save extracted geometric features as JSON."""

    data = {
        "image_width": image_width,
        "image_height": image_height,
        "features": features
    }

    with open(output_path, "w") as file:
        json.dump(data, file, indent=4)

    print("Geometric features saved:", output_path)


def load_image(image_path):
    """Load the original sketch image."""

    image = cv2.imread(str(image_path))

    if image is None:
        raise ValueError(f"Unable to load image: {image_path}")

    return image


def convert_grayscale(image):
    """Convert color image into grayscale."""

    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def remove_noise(gray):
    """Remove noise using Gaussian Blur."""

    return cv2.GaussianBlur(gray, (5, 5), 0)


def apply_threshold(blurred):
    """Convert image into black and white."""

    return cv2.adaptiveThreshold(
        blurred,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        11,
        2
    )


def detect_edges(blurred):
    """Detect edges using Canny."""

    return cv2.Canny(blurred, 50, 150)


def clean_edges(edges):
    """Close small gaps in edges."""

    kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT, (3, 3)
    )

    return cv2.morphologyEx(
        edges,
        cv2.MORPH_CLOSE,
        kernel
    )


def extract_contours(cleaned):
    """Extract shape boundaries."""

    contours, hierarchy = cv2.findContours(
        cleaned.copy(),
        cv2.RETR_TREE,
        cv2.CHAIN_APPROX_SIMPLE
    )

    return contours, hierarchy



def preprocess_image(image_path, output_dir):
    """Run the complete preprocessing pipeline."""

    os.makedirs(output_dir, exist_ok=True)

    image = load_image(image_path)

    gray = convert_grayscale(image)
    blurred = remove_noise(gray)
    binary = apply_threshold(blurred)
    edges = detect_edges(blurred)
    cleaned = clean_edges(edges)

    contours, hierarchy = cv2.findContours(
        cleaned.copy(),
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    results = {
        "grayscale": gray,
        "blurred": blurred,
        "binary": binary,
        "edges": edges,
        "cleaned_edges": cleaned
    }

    for name, result in results.items():
        output_path = os.path.join(
            output_dir, name + ".png"
        )
        cv2.imwrite(output_path, result)

    print("Preprocessing completed!")
    print("Image dimensions:", image.shape[1], "x", image.shape[0])
    print("Contours detected:", len(contours))

    return {
        "images": results,
        "contours": contours,
        "hierarchy": hierarchy,
        "width": image.shape[1],
        "height": image.shape[0]
    }


def classify_shape(contour):
    """Classify basic geometric shapes."""

    perimeter = cv2.arcLength(contour, True)

    if perimeter == 0:
        return "unknown"

    x, y, width, height = cv2.boundingRect(contour)
    area = cv2.contourArea(contour)

    # Detect long, thin contours as lines
    if width > 5 * height or height > 5 * width:
        return "line"

    approx = cv2.approxPolyDP(
        contour,
        0.02 * perimeter,
        True
    )

    vertices = len(approx)

    if vertices == 3:
        return "triangle"

    elif vertices == 4:
        ratio = width / float(height)

        if 0.90 <= ratio <= 1.10:
            return "square"

        return "rectangle"

    elif vertices >= 7:
        circularity = (4 * 3.14159 * area) / (perimeter * perimeter)

        if circularity > 0.75:
            return "circle"

    return "unknown"


def extract_geometric_features(contours):
    """Extract shape information from filtered contours."""

    features = []

    for contour in contours:

        x, y, width, height = cv2.boundingRect(contour)

        area = cv2.contourArea(contour)

        shape = classify_shape(contour)

        feature = {
            "shape": shape,
            "x": int(x),
            "y": int(y),
            "width": int(width),
            "height": int(height),
            "area": float(area)
        }

        if shape == "circle":
            (center_x, center_y), radius = cv2.minEnclosingCircle(contour)

            feature["center"] = {
                "x": float(center_x),
                "y": float(center_y)
            }

            feature["radius"] = float(radius)

        features.append(feature)

    return features
def filter_contours(contours, min_area=100):
    """Remove tiny unwanted contours."""

    filtered = []

    for contour in contours:
        area = cv2.contourArea(contour)

        if area >= min_area:
            filtered.append(contour)

    return filtered

def filter_contours(contours, min_area=100):
    """Remove tiny unwanted contours."""

    filtered = []

    for contour in contours:
        area = cv2.contourArea(contour)

        if area >= min_area:
            filtered.append(contour)

    return filtered
