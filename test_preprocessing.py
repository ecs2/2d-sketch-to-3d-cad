
from src.preprocessing.preprocess import preprocess_image

result = preprocess_image(
    "sample_sketch.jpg",
    "processed"
)

print("\nTesting completed successfully!")
print("Width:", result["width"])
print("Height:", result["height"])
print("Contours:", len(result["contours"]))
