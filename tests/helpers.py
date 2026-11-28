"""Budowanie sztucznych próbek w formacie trackera."""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from classify import Classifier, load_rules  # noqa: E402

CHROME_VIDEO = ["Google Chrome Helper (Renderer)"]


def rules() -> dict:
    return load_rules(os.path.join(ROOT, "rules.example.json"))   # testy zawsze na przykładzie z repo


def clf() -> Classifier:
    return Classifier(rules())


def intellij(frac=1.0):
    return {"app": "IntelliJ IDEA", "bundle": "com.jetbrains.intellij", "title": "worktracker – Main.java", "frac": frac}


def chrome(url, title="", frac=1.0):
    return {"app": "Google Chrome", "bundle": "com.google.Chrome", "title": title, "url": url,
            "browser": True, "frac": frac}


def chrome_no_url(frac=1.0):
    return {"app": "Google Chrome", "bundle": "com.google.Chrome", "browser": True, "frac": frac}


def preview(path="", title="", app="Preview", frac=0.8):
    return {"app": app, "bundle": "com.apple.Preview", "title": title, "path": path, "frac": frac}


def finder(frac=0.4):
    return {"app": "Finder", "bundle": "com.apple.finder", "title": "Pobrane", "frac": frac}


def claude_app(frac=1.0):
    return {"app": "Claude", "bundle": "com.anthropic.claudefordesktop", "frac": frac}


def sample(front, front_screen, screens, mouse=None, video=(), locked=False):
    """front: okno z fokusem (albo None = pulpit); screens: lista list okien na monitor."""
    f = {k: v for k, v in (front or {"app": "Finder", "bundle": "com.apple.finder"}).items() if k != "frac"}
    f["screen"] = front_screen
    return {
        "locked": locked,
        "front": f,
        "mouse": front_screen if mouse is None else mouse,
        "screens": screens,
        "video": list(video),
    }


PDF_PATH = "/Users/jan/Kurs/Debugger w IntelliJ IDEA.pdf"
HTML_URL = "file:///Users/jan/Kurs/Adnotacje,%20dynamic%20proxy%20i%20Lombok.html"
