import json
import numpy as np
import keras
from keras import layers, models, callbacks
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report, confusion_matrix

d = np.load("static_features.npz")
X_train, y_train = d["X_train"], d["y_train"]
X_test, y_test = d["X_test"], d["y_test"]
classes = [str(c) for c in d["classes"]]
print("Train:", X_train.shape, "Test:", X_test.shape)
print("Classes:", classes)

# Validation set taken from train (used for early stopping)
X_tr, X_val, y_tr, y_val = train_test_split(
    X_train, y_train, test_size=0.15, stratify=y_train, random_state=42)

# Light augmentation: jittered copies
X_tr_aug = np.concatenate([X_tr, X_tr + np.random.normal(0, 0.01, X_tr.shape)])
y_tr_aug = np.concatenate([y_tr, y_tr])

model = models.Sequential([
    layers.Input(shape=(126,)),
    layers.Dense(256, activation="relu"), layers.Dropout(0.3),
    layers.Dense(128, activation="relu"), layers.Dropout(0.3),
    layers.Dense(len(classes), activation="softmax"),
])
model.compile("adam", "sparse_categorical_crossentropy", metrics=["accuracy"])

model.fit(X_tr_aug, y_tr_aug,
          validation_data=(X_val, y_val),
          epochs=100, batch_size=32,
          callbacks=[callbacks.EarlyStopping(patience=10, restore_best_weights=True)])

print("\n=== TEST SET RESULTS ===")
pred = model.predict(X_test).argmax(1)
print(classification_report(y_test, pred, target_names=classes))
print("Confusion matrix (rows = true, columns = predicted):")
print(confusion_matrix(y_test, pred))

model.save("bim_static.keras")
json.dump(classes, open("classes.json", "w"))
print("Saved bim_static.keras and classes.json")