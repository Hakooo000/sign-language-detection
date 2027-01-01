import numpy as np
import mediapipe as mp

mp_hands = mp.solutions.hands


def hand_features(results):
    """126 features: [0:63] left hand, [63:126] right hand. Wrist-centered and scaled."""
    feats = np.zeros(126)
    if results.multi_hand_landmarks:
        for lm, handed in zip(results.multi_hand_landmarks, results.multi_handedness):
            pts = np.array([[p.x, p.y, p.z] for p in lm.landmark])
            pts = pts - pts[0]
            pts = pts / (np.abs(pts).max() + 1e-6)
            off = 0 if handed.classification[0].label == "Left" else 63
            feats[off:off + 63] = pts.flatten()
    return feats