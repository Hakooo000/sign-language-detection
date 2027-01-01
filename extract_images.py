import os, cv2, numpy as np
from static_utils import *

# Point this at RAW (or CROP). The script searches inside for folders named "train" and "test".
ROOT = r"MyWSL\MyWSL2023\New folder\MyWSL2023\RAW"
# For the cropped version use:  ...\MyWSL2023\CROP

EXTS = (".jpg", ".jpeg", ".png", ".bmp")


def find_split(root, name):
    for dirpath, dirnames, _ in os.walk(root):
        if os.path.basename(dirpath).lower() == name:
            return dirpath
    return None


train_dir = find_split(ROOT, "train")
test_dir = find_split(ROOT, "test")
print("train folder:", train_dir)
print("test folder: ", test_dir)
if train_dir is None or test_dir is None:
    raise SystemExit("Could not find train/test folders. Check ROOT.")

classes = sorted(d for d in os.listdir(train_dir) if os.path.isdir(os.path.join(train_dir, d)))
print("Classes:", classes)


def extract_split(split_dir, hands):
    X, y = [], []
    for ci, c in enumerate(classes):
        cdir = os.path.join(split_dir, c)
        if not os.path.isdir(cdir):
            print(f"  WARNING: folder '{c}' missing in {split_dir}")
            continue
        total, skipped = 0, 0
        for f in os.listdir(cdir):
            if not f.lower().endswith(EXTS):
                continue
            img = cv2.imread(os.path.join(cdir, f))
            if img is None:
                continue
            total += 1
            res = hands.process(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
            if not res.multi_hand_landmarks:
                skipped += 1
                continue
            X.append(hand_features(res))
            y.append(ci)
        print(f"  {c}: {total} images, skipped {skipped} (no hand detected)")
    return np.array(X), np.array(y)


with mp_hands.Hands(static_image_mode=True, max_num_hands=2,
                    min_detection_confidence=0.5) as hands:
    print("\nTRAIN")
    X_train, y_train = extract_split(train_dir, hands)
    print("\nTEST")
    X_test, y_test = extract_split(test_dir, hands)

np.savez("static_features.npz",
         X_train=X_train, y_train=y_train,
         X_test=X_test, y_test=y_test,
         classes=np.array(classes))
print(f"\nSaved. Train: {len(X_train)} samples, Test: {len(X_test)} samples")