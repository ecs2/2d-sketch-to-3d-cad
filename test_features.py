
from src.preprocessing.preprocess import (
    preprocess_image,
    filter_contours,
    extract_geometric_features,
    save_features_json
)

result = preprocess_image(
    "sample_sketch.jpg",
    "processed"
)

filtered = filter_contours(
    result["contours"],
    min_area=100
)

features = extract_geometric_features(filtered)



print("\nGEOMETRIC FEATURES")
print("------------------")

for feature in features:
    print(feature)

print("\nTotal contours:", len(result["contours"]))
print("Filtered contours:", len(filtered))
print("Features extracted:", len(features))

save_features_json(
    features,
    result["width"],
    result["height"],
    "processed/features.json"
)