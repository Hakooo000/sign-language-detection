import json, cv2, numpy as np
from collections import deque
import tensorflow as tf
from static_utils import *

model = tf.keras.models.load_model("bim_static.keras")
classes = json.load(open("classes.json"))
recent = deque(maxlen=7)
label = ""

cap = cv2.VideoCapture(0)
with mp_hands.Hands(max_num_hands=2, min_detection_confidence=0.6,
                    min_tracking_confidence=0.5) as hands:
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        res = hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        if res.multi_hand_landmarks:
            p = model.predict(hand_features(res)[None], verbose=0)[0]
            i = int(p.argmax())
            if p[i] > 0.8:
                recent.append(i)
                if recent.count(i) >= 4:
                    label = f"{classes[i]} ({p[i]:.0%})"
        else:
            recent.clear()
            label = ""
        cv2.putText(frame, label, (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        cv2.imshow("BIM static", frame)
        if cv2.waitKey(10) & 0xFF == ord("q"):
            break
cap.release()
cv2.destroyAllWindows()