import os, json, queue, threading, time
from collections import deque
import tkinter as tk

import cv2
import numpy as np
from PIL import Image, ImageTk
import mediapipe as mp
import keras

from static_utils import hand_features, mp_hands

mp_draw = mp.solutions.drawing_utils

# ------------------------- SETTINGS -------------------------
# Use the same folder you used in extract_images.py (RAW or CROP)
DATA_ROOT = r"MyWSL\MyWSL2023\New folder\MyWSL2023\RAW"
MODEL_FILE = "bim_static.keras"
CLASSES_FILE = "classes.json"

MEANINGS = {
    "air": "water", "demam": "fever", "dengar": "to hear / listen",
    "makan": "to eat", "minum": "to drink", "salah": "wrong / mistake",
    "saya": "I / me", "senyap": "quiet / silent", "tidur": "to sleep",
    "waktu": "time",
}

BG, PANEL, ACCENT, TEXT, MUTED = "#1e1f26", "#2a2c36", "#4f8cff", "#f2f3f7", "#9aa0b4"
IMG_EXTS = (".jpg", ".jpeg", ".png", ".bmp")


# ------------------------- VOICE -------------------------
class Speaker:
    """Windows SAPI voice running in its own thread (reliable for repeated speech)."""

    def __init__(self):
        self.q = queue.Queue()
        self.voice_name = "starting..."
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            voice = win32com.client.Dispatch("SAPI.SpVoice")
        except Exception as e:
            self.voice_name = f"unavailable ({e})"
            return

        # Prefer a Malay voice (language id 43E = ms-MY, 83E = ms-BN)
        chosen = None
        try:
            voices = voice.GetVoices()
            for i in range(voices.Count):
                v = voices.Item(i)
                try:
                    lang = v.GetAttribute("Language").upper()
                except Exception:
                    lang = ""
                desc = v.GetDescription().lower()
                if "43E" in lang or "83E" in lang or "malay" in desc:
                    chosen = v
                    break
        except Exception:
            pass

        if chosen is not None:
            voice.Voice = chosen
            self.voice_name = chosen.GetDescription()
        else:
            self.voice_name = voice.Voice.GetDescription() + " (no Malay voice installed)"

        voice.Rate = 0        # range -10 to 10
        voice.Volume = 100

        while True:
            text = self.q.get()
            if text is None:
                break
            try:
                voice.Speak(text)          # blocks until finished, inside this thread only
            except Exception as e:
                print("Voice error:", e)

    def say(self, text):
        with self.q.mutex:
            self.q.queue.clear()           # drop old backlog, speak the newest word
        self.q.put(text)

    def stop(self):
        self.q.put(None)


# ------------------------- HELPERS -------------------------
def find_train_dir(root):
    for dirpath, _, _ in os.walk(root):
        if os.path.basename(dirpath).lower() == "train":
            return dirpath
    return None


def first_image(folder):
    if not os.path.isdir(folder):
        return None
    for f in sorted(os.listdir(folder)):
        if f.lower().endswith(IMG_EXTS):
            return os.path.join(folder, f)
    return None


# ------------------------- PAGE 1: INSTRUCTIONS -------------------------
class InstructionsPage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG)
        tk.Label(self, text="How to Use", font=("Segoe UI", 22, "bold"),
                 bg=BG, fg=TEXT).pack(anchor="w", padx=30, pady=(25, 10))

        box = tk.Text(self, bg=PANEL, fg=TEXT, font=("Segoe UI", 12), wrap="word",
                      relief="flat", padx=20, pady=15, spacing3=6, cursor="arrow")
        box.pack(fill="both", expand=True, padx=30, pady=(0, 25))
        box.tag_configure("h", font=("Segoe UI", 14, "bold"), foreground=ACCENT, spacing1=12)

        content = [
            ("h", "What this app does\n"),
            ("", "It recognises 10 Malay Sign Language (BIM) signs from your webcam, shows the "
                 "word on screen, and says it out loud.\n"),
            ("h", "Steps\n"),
            ("", "1.  Open  Detectable Signs  to see the 10 signs the model knows. "
                 "Click a card to hear the word.\n"
                 "2.  Open  Live Detection  and click  Start Camera.\n"
                 "3.  Stand about 50 cm from the camera, with your hand fully in the frame, "
                 "in good light and in front of a plain background.\n"
                 "4.  Make a sign and hold it steady for about one second.\n"
                 "5.  The word and confidence appear on the right. If  Voice  is ticked, "
                 "the app speaks it.\n"
                 "6.  Click  Stop Camera  when you are done.\n"),
            ("h", "Controls on the Live page\n"),
            ("", "•  Voice: turn the spoken translation on or off.\n"
                 "•  Mirror camera: flip the image. Try this if the results look wrong.\n"
                 "•  Confidence: how sure the model must be before it shows a word. "
                 "Higher means fewer mistakes but slower detection.\n"
                 "•  Test voice: checks that your speakers work.\n"),
            ("h", "If something goes wrong\n"),
            ("", "•  Black or no camera image: close Zoom, Teams, or other apps using the camera.\n"
                 "•  Wrong or flickering words: improve the light, move closer, or raise the confidence.\n"
                 "•  Always wrong: tick Mirror camera.\n"
                 "•  No Malay voice: go to Windows Settings > Time & language > Speech > "
                 "Add voices, install Malay (Malaysia), then restart the app.\n"),
            ("h", "Good to know\n"),
            ("", "The model was trained on a small public dataset (5 people, indoor light), so it works "
                 "best in similar conditions. It only knows these 10 words and will always pick "
                 "the closest one."),
        ]
        for tag, text in content:
            box.insert("end", text, tag)
        box.config(state="disabled")

    def on_show(self): pass
    def on_hide(self): pass


# ------------------------- PAGE 2: DETECTABLE SIGNS -------------------------
class GalleryPage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG)
        self.app = app
        self.photos = []   # keep references so images don't disappear

        tk.Label(self, text="Detectable Signs", font=("Segoe UI", 22, "bold"),
                 bg=BG, fg=TEXT).pack(anchor="w", padx=30, pady=(25, 0))
        tk.Label(self, text="Example images from the dataset. Click a card to hear the word.",
                 font=("Segoe UI", 11), bg=BG, fg=MUTED).pack(anchor="w", padx=30, pady=(0, 10))

        grid = tk.Frame(self, bg=BG)
        grid.pack(padx=20, pady=5)

        train_dir = find_train_dir(DATA_ROOT)
        if train_dir is None:
            tk.Label(grid, text=f"Dataset folder not found:\n{DATA_ROOT}\nCheck DATA_ROOT in app.py",
                     bg=BG, fg="#ff7b7b", font=("Segoe UI", 12)).pack(pady=40)
            return

        for n, word in enumerate(app.classes):
            card = tk.Frame(grid, bg=PANEL, padx=8, pady=8, cursor="hand2")
            card.grid(row=n // 5, column=n % 5, padx=8, pady=8)

            path = first_image(os.path.join(train_dir, word))
            if path:
                img = Image.open(path).convert("RGB")
                img.thumbnail((170, 170))
                photo = ImageTk.PhotoImage(img)
                self.photos.append(photo)
                pic = tk.Label(card, image=photo, bg=PANEL)
            else:
                pic = tk.Label(card, text="(no image)", width=20, height=9, bg=PANEL, fg=MUTED)
            pic.pack()

            name = tk.Label(card, text=word.upper(), font=("Segoe UI", 13, "bold"), bg=PANEL, fg=TEXT)
            name.pack(pady=(6, 0))
            meaning = tk.Label(card, text=MEANINGS.get(word, ""), font=("Segoe UI", 10),
                               bg=PANEL, fg=MUTED)
            meaning.pack()

            for w in (card, pic, name, meaning):
                w.bind("<Button-1>", lambda e, t=word: app.speaker.say(t))

    def on_show(self): pass
    def on_hide(self): pass


# ------------------------- PAGE 3: LIVE DETECTION -------------------------
class LivePage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG)
        self.app = app
        self.cap = None
        self.hands = None
        self.running = False
        self.after_id = None
        self.recent = deque(maxlen=7)
        self.last_spoken = ""
        self.last_hand = 0.0

        self.voice_on = tk.BooleanVar(value=True)
        self.mirror = tk.BooleanVar(value=False)
        self.thresh = tk.DoubleVar(value=0.80)

        tk.Label(self, text="Live Detection", font=("Segoe UI", 22, "bold"),
                 bg=BG, fg=TEXT).grid(row=0, column=0, columnspan=2, sticky="w", padx=30, pady=(25, 10))

        # Left: camera
        self.video = tk.Label(self, bg="black", width=640, height=480)
        self.video.grid(row=1, column=0, padx=(30, 15), pady=5, sticky="n")
        self._placeholder()

        # Right: results and controls
        side = tk.Frame(self, bg=PANEL, padx=20, pady=15)
        side.grid(row=1, column=1, padx=(0, 30), pady=5, sticky="ns")

        tk.Label(side, text="Translation", font=("Segoe UI", 11), bg=PANEL, fg=MUTED).pack(anchor="w")
        self.word_lbl = tk.Label(side, text="—", font=("Segoe UI", 34, "bold"),
                                 bg=PANEL, fg=ACCENT, width=11, anchor="w")
        self.word_lbl.pack(anchor="w")
        self.meaning_lbl = tk.Label(side, text="", font=("Segoe UI", 11), bg=PANEL, fg=TEXT)
        self.meaning_lbl.pack(anchor="w")
        self.conf_lbl = tk.Label(side, text="Show a sign to the camera", font=("Segoe UI", 11),
                                 bg=PANEL, fg=MUTED)
        self.conf_lbl.pack(anchor="w", pady=(2, 12))

        self.start_btn = tk.Button(side, text="Start Camera", font=("Segoe UI", 12, "bold"),
                                   bg=ACCENT, fg="white", relief="flat", padx=14, pady=6,
                                   command=self.toggle)
        self.start_btn.pack(fill="x", pady=(0, 10))

        tk.Checkbutton(side, text="Voice", variable=self.voice_on, bg=PANEL, fg=TEXT,
                       selectcolor=BG, activebackground=PANEL, activeforeground=TEXT,
                       font=("Segoe UI", 11)).pack(anchor="w")
        tk.Checkbutton(side, text="Mirror camera", variable=self.mirror, bg=PANEL, fg=TEXT,
                       selectcolor=BG, activebackground=PANEL, activeforeground=TEXT,
                       font=("Segoe UI", 11)).pack(anchor="w")

        tk.Label(side, text="Confidence", font=("Segoe UI", 11), bg=PANEL, fg=MUTED).pack(anchor="w", pady=(8, 0))
        tk.Scale(side, variable=self.thresh, from_=0.50, to=0.99, resolution=0.01,
                 orient="horizontal", bg=PANEL, fg=TEXT, highlightthickness=0,
                 troughcolor=BG).pack(fill="x")

        tk.Button(side, text="Test voice", bg=BG, fg=TEXT, relief="flat", pady=4,
                  command=lambda: app.speaker.say("Selamat datang")).pack(fill="x", pady=(6, 8))
        self.voice_lbl = tk.Label(side, text="Voice: ...", font=("Segoe UI", 9), bg=PANEL,
                                  fg=MUTED, wraplength=230, justify="left")
        self.voice_lbl.pack(anchor="w")

        tk.Label(side, text="History", font=("Segoe UI", 11), bg=PANEL, fg=MUTED).pack(anchor="w", pady=(10, 0))
        self.history = tk.Listbox(side, height=5, bg=BG, fg=TEXT, relief="flat",
                                  font=("Segoe UI", 11), highlightthickness=0)
        self.history.pack(fill="x")

    def _placeholder(self):
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.putText(blank, "Camera is off", (200, 245), cv2.FONT_HERSHEY_SIMPLEX,
                    1, (150, 150, 150), 2)
        self._show(blank)

    def _show(self, bgr):
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        img = ImageTk.PhotoImage(Image.fromarray(rgb))
        self.video.configure(image=img, width=640, height=480)
        self.video.image = img

    def toggle(self):
        self.stop() if self.running else self.start()

    def start(self):
        self.cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not self.cap.isOpened():
            self.cap = cv2.VideoCapture(0)
        if not self.cap.isOpened():
            self.conf_lbl.config(text="Cannot open camera. Close other apps using it.")
            return
        self.hands = mp_hands.Hands(max_num_hands=2, min_detection_confidence=0.6,
                                    min_tracking_confidence=0.5)
        self.recent.clear()
        self.last_spoken = ""
        self.running = True
        self.start_btn.config(text="Stop Camera", bg="#d9534f")
        self.after(1500, self._refresh_voice_label)
        self._update()

    def stop(self):
        self.running = False
        if self.after_id:
            self.after_cancel(self.after_id)
            self.after_id = None
        if self.cap:
            self.cap.release()
            self.cap = None
        if self.hands:
            self.hands.close()
            self.hands = None
        self.start_btn.config(text="Start Camera", bg=ACCENT)
        self.word_lbl.config(text="—")
        self.meaning_lbl.config(text="")
        self._placeholder()

    def _refresh_voice_label(self):
        self.voice_lbl.config(text=f"Voice: {self.app.speaker.voice_name}")

    def _update(self):
        if not self.running:
            return
        ok, frame = self.cap.read()
        if ok:
            if self.mirror.get():
                frame = cv2.flip(frame, 1)
            res = self.hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            now = time.time()

            if res.multi_hand_landmarks:
                self.last_hand = now
                for lm in res.multi_hand_landmarks:
                    mp_draw.draw_landmarks(frame, lm, mp_hands.HAND_CONNECTIONS)
                x = hand_features(res)[None].astype("float32")
                p = self.app.model(x, training=False).numpy()[0]
                i = int(p.argmax())
                conf = float(p[i])
                self.recent.append(i if conf >= self.thresh.get() else -1)
                if i != -1 and self.recent.count(i) >= 4 and conf >= self.thresh.get():
                    self._set_result(i, conf)
                else:
                    self.conf_lbl.config(text="Hold the sign steady...")
            elif now - self.last_hand > 1.5:
                self.recent.clear()
                self.last_spoken = ""
                self.word_lbl.config(text="—")
                self.meaning_lbl.config(text="")
                self.conf_lbl.config(text="No hand detected")

            self._show(cv2.resize(frame, (640, 480)))
        self.after_id = self.after(15, self._update)

    def _set_result(self, i, conf):
        word = self.app.classes[i]
        self.word_lbl.config(text=word.upper())
        self.meaning_lbl.config(text=MEANINGS.get(word, ""))
        self.conf_lbl.config(text=f"Confidence: {conf:.0%}")
        if word != self.last_spoken:
            self.history.insert(0, f"{time.strftime('%H:%M:%S')}  {word}")
            if self.voice_on.get():
                self.app.speaker.say(word)
            self.last_spoken = word

    def on_show(self): pass
    def on_hide(self): self.stop()      # camera light off when leaving the page


# ------------------------- MAIN APP -------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("BIM Sign Language Translator")
        self.geometry("1050x730")
        self.configure(bg=BG)
        self.minsize(1000, 700)

        self.speaker = Speaker()
        self.model = keras.models.load_model(MODEL_FILE)
        self.classes = json.load(open(CLASSES_FILE))

        # Top menu bar
        bar = tk.Frame(self, bg=PANEL)
        bar.pack(fill="x")
        tk.Label(bar, text="  BIM Translator", font=("Segoe UI", 14, "bold"),
                 bg=PANEL, fg=TEXT).pack(side="left", padx=10, pady=10)

        self.container = tk.Frame(self, bg=BG)
        self.container.pack(fill="both", expand=True)

        self.pages = {
            "Instructions": InstructionsPage(self.container, self),
            "Detectable Signs": GalleryPage(self.container, self),
            "Live Detection": LivePage(self.container, self),
        }
        self.buttons = {}
        for name in self.pages:
            b = tk.Button(bar, text=name, font=("Segoe UI", 11), bg=PANEL, fg=TEXT,
                          relief="flat", padx=16, pady=8, activebackground=ACCENT,
                          activeforeground="white", command=lambda n=name: self.show(n))
            b.pack(side="left", padx=2, pady=6)
            self.buttons[name] = b

        self.current = None
        self.show("Instructions")
        self.protocol("WM_DELETE_WINDOW", self.close)

    def show(self, name):
        if self.current:
            self.pages[self.current].on_hide()
            self.pages[self.current].pack_forget()
        self.pages[name].pack(fill="both", expand=True)
        self.pages[name].on_show()
        for n, b in self.buttons.items():
            b.config(bg=ACCENT if n == name else PANEL,
                     fg="white" if n == name else TEXT)
        self.current = name

    def close(self):
        self.pages["Live Detection"].stop()
        self.speaker.stop()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()