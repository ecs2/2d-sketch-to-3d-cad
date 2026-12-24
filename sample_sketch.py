
import cv2
import numpy as np

# Create a white drawing sheet
image = np.full((500, 600, 3), 255, dtype=np.uint8)

# Draw rectangle
cv2.rectangle(image, (100, 100), (300, 300), (0, 0, 0), 3)

# Draw circle
cv2.circle(image, (420, 200), 70, (0, 0, 0), 3)

# Draw horizontal line
cv2.line(image, (100, 350), (450, 350), (0, 0, 0), 3)

# Save sample sketch
cv2.imwrite("sample_sketch.jpg", image)

print("Sample engineering sketch created!")
