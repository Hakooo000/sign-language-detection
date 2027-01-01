import cv2, numpy as np, mediapipe as mp, tensorflow as tf
print("OpenCV:", cv2.__version__)
print("NumPy:", np.__version__)
print("MediaPipe:", mp.__version__)
print("TensorFlow:", tf.__version__)
print("Hands available:", hasattr(mp.solutions, "hands"))

