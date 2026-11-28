#!/usr/bin/env python3
"""
Duże okno na środku ekranu - przypomnienie, że się opierdalasz.

  .venv/bin/python popup.py                         # podgląd z tekstem z rules.json
  .venv/bin/python popup.py --sub "2 min (Instagram)" --image ~/Pictures/tlo.jpg
  .venv/bin/python popup.py --reply                 # podgląd okna po "Idę się opierdalać"

Uruchamia je tracker.py, gdy opierdalanie trwa dłużej niż nudge_after_minutes
(przy "nudge_style": "popup"). Okno jest nad wszystkimi innymi, znika po kliknięciu
przycisku albo samo po nudge_popup_seconds. Po "Idę się opierdalać" pokazuje się drugie
okno (nudge_snooze_text + nudge_snooze_image), a następne przypomnienie przychodzi
dopiero po nudge_snooze_minutes.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TEXT = "Wracasz do roboty?"
DEFAULT_REPLY = "Dobry wybór 😏"


def load_settings(path: str | None = None) -> dict:
    try:
        path = path or os.path.join(HERE, "rules.json")
        if not os.path.exists(path):
            path = os.path.join(HERE, "rules.example.json")
        with open(path, encoding="utf-8") as f:
            r = json.load(f)
    except (OSError, ValueError):
        r = {}
    return {
        "text": r.get("nudge_popup_text") or DEFAULT_TEXT,
        "image": resolve_image(r.get("nudge_popup_image") or ""),
        "seconds": float(r.get("nudge_popup_seconds", 60)),
        "snooze": float(r.get("nudge_snooze_minutes", 8)),
        "reply_text": r.get("nudge_snooze_text") or DEFAULT_REPLY,
        "reply_image": resolve_image(r.get("nudge_snooze_image") or ""),
        "reply_seconds": float(r.get("nudge_snooze_popup_seconds", 6)),
    }


def resolve_image(path: str) -> str:
    """~/... albo ścieżka absolutna; sama nazwa pliku = plik w folderze worktrackera."""
    if not path:
        return ""
    path = os.path.expanduser(path)
    return path if os.path.isabs(path) else os.path.join(HERE, path)


def cover_frame(img_w: float, img_h: float, box_w: float, box_h: float) -> tuple[float, float, float, float]:
    """Ramka obrazka wypełniająca całe okno bez zniekształceń (jak CSS background-size: cover)."""
    if img_w <= 0 or img_h <= 0:
        return 0.0, 0.0, box_w, box_h
    s = max(box_w / img_w, box_h / img_h)
    w, h = img_w * s, img_h * s
    return (box_w - w) / 2, (box_h - h) / 2, w, h


def run(s: dict, sub: str, reply_only: bool = False) -> None:  # pragma: no cover - wymaga macOS
    import objc
    import AppKit as A
    from AppKit import NSApplication, NSButton, NSColor, NSFont, NSImage, NSImageView, NSShadow, NSSound, \
        NSTextField, NSView, NSWindow
    from Foundation import NSMakeRect, NSMakeSize, NSObject, NSTimer

    def c(name, default):   # stałe AppKit z bezpiecznym zapasem (różne wersje pyobjc)
        return getattr(A, name, default)

    NSApplicationActivationPolicyAccessory = c("NSApplicationActivationPolicyAccessory", 1)
    NSBackingStoreBuffered = c("NSBackingStoreBuffered", 2)
    NSBezelStyleRounded = c("NSBezelStyleRounded", 1)
    NSImageScaleAxesIndependently = c("NSImageScaleAxesIndependently", 1)
    NSStatusWindowLevel = c("NSStatusWindowLevel", 25)
    NSTextAlignmentCenter = c("NSTextAlignmentCenter", 1)
    NSWindowCollectionBehaviorCanJoinAllSpaces = c("NSWindowCollectionBehaviorCanJoinAllSpaces", 1)
    NSWindowCollectionBehaviorFullScreenAuxiliary = c("NSWindowCollectionBehaviorFullScreenAuxiliary", 1 << 8)
    NSWindowStyleMaskClosable = c("NSWindowStyleMaskClosable", 2)
    NSWindowStyleMaskFullSizeContentView = c("NSWindowStyleMaskFullSizeContentView", 1 << 15)
    NSWindowStyleMaskTitled = c("NSWindowStyleMaskTitled", 1)

    W, H = 760.0, 460.0

    class Delegate(NSObject):
        @objc.python_method
        def build(self, text: str, small_text: str, image: str, buttons: list[tuple[str, str]], seconds: float):
            """Jedno okno: obrazek w tle, duży napis, przyciski [(tytuł, selektor)]."""
            style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskFullSizeContentView
            win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                NSMakeRect(0, 0, W, H), style, NSBackingStoreBuffered, False)
            win.setTitlebarAppearsTransparent_(True)
            win.setTitle_("")
            win.setLevel_(NSStatusWindowLevel)
            win.setCollectionBehavior_(NSWindowCollectionBehaviorCanJoinAllSpaces
                                       | NSWindowCollectionBehaviorFullScreenAuxiliary)
            win.setBackgroundColor_(NSColor.colorWithCalibratedWhite_alpha_(0.08, 1.0))
            win.setReleasedWhenClosed_(False)
            win.setDelegate_(self)
            root = win.contentView()

            img = NSImage.alloc().initWithContentsOfFile_(image) if image and os.path.exists(image) else None
            if img is not None:
                size = img.size()
                x, y, w, h = cover_frame(size.width, size.height, W, H)
                iv = NSImageView.alloc().initWithFrame_(NSMakeRect(x, y, w, h))
                iv.setImageScaling_(NSImageScaleAxesIndependently)
                iv.setImage_(img)
                root.addSubview_(iv)
                shade = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, W, H))
                shade.setWantsLayer_(True)
                shade.layer().setBackgroundColor_(NSColor.colorWithCalibratedWhite_alpha_(0.0, 0.45).CGColor())
                root.addSubview_(shade)

            shadow = NSShadow.alloc().init()
            shadow.setShadowBlurRadius_(8.0)
            shadow.setShadowOffset_(NSMakeSize(0, -2))
            shadow.setShadowColor_(NSColor.colorWithCalibratedWhite_alpha_(0.0, 0.9))

            title = NSTextField.wrappingLabelWithString_(text)
            title.setFont_(NSFont.boldSystemFontOfSize_(38))
            title.setTextColor_(NSColor.whiteColor())
            title.setAlignment_(NSTextAlignmentCenter)
            title.setShadow_(shadow)
            title.setFrame_(NSMakeRect(50, 190, W - 100, 170))
            root.addSubview_(title)

            if small_text:
                small = NSTextField.labelWithString_(small_text)
                small.setFont_(NSFont.systemFontOfSize_(17))
                small.setTextColor_(NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.85))
                small.setAlignment_(NSTextAlignmentCenter)
                small.setShadow_(shadow)
                small.setFrame_(NSMakeRect(50, 140, W - 100, 26))
                root.addSubview_(small)

            widths = [200 if i == 0 else 170 for i in range(len(buttons))]
            x = W / 2 - (sum(widths) + 10 * (len(buttons) - 1)) / 2
            for i, (label, sel) in enumerate(buttons):
                b = NSButton.buttonWithTitle_target_action_(label, self, sel)
                b.setBezelStyle_(NSBezelStyleRounded)
                if i == 0:
                    b.setFont_(NSFont.boldSystemFontOfSize_(16))
                    b.setKeyEquivalent_("\r")
                b.setFrame_(NSMakeRect(x, 55, widths[i], 44))
                root.addSubview_(b)
                x += widths[i] + 10

            self.win = win
            win.center()
            win.makeKeyAndOrderFront_(None)
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            if self.timer is not None:
                self.timer.invalidate()
            self.timer = None
            if seconds > 0:
                self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                    seconds, self, "close:", None, False)

        def applicationDidFinishLaunching_(self, _n):
            self.timer = None
            self.switching = False
            if reply_only:
                self.show_reply()
                return
            snd = NSSound.soundNamed_("Glass")
            if snd is not None:
                snd.play()
            self.build(s["text"], sub, s["image"],
                       [("Wracam do roboty", "close:"), ("Idę się opierdalać", "snooze:")], s["seconds"])

        @objc.python_method
        def show_reply(self):
            self.build(s["reply_text"], "", s["reply_image"], [("OK", "close:")], s["reply_seconds"])

        def snooze_(self, _sender):
            sys.path.insert(0, HERE)
            from notify import write_snooze
            write_snooze(s["snooze"], time.time())
            # zamiast zamykać aplikację - podmień okno na odpowiedź
            self.switching = True
            old = self.win
            old.setDelegate_(None)
            old.orderOut_(None)
            self.show_reply()
            self.switching = False

        def close_(self, _sender):
            NSApplication.sharedApplication().terminate_(None)

        def windowWillClose_(self, _n):
            if not self.switching:
                NSApplication.sharedApplication().terminate_(None)

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    d = Delegate.alloc().init()
    app.setDelegate_(d)
    app.run()


def main() -> None:
    s = load_settings()
    ap = argparse.ArgumentParser(description="Okno z przypomnieniem o opierdalaniu")
    ap.add_argument("--text", default=s["text"])
    ap.add_argument("--sub", default="")
    ap.add_argument("--image", default=s["image"])
    ap.add_argument("--seconds", type=float, default=s["seconds"])
    ap.add_argument("--reply", action="store_true", help="pokaż od razu okno po 'Idę się opierdalać'")
    a = ap.parse_args()
    if sys.platform != "darwin":
        sys.exit("Okno działa tylko na macOS.")
    s.update(text=a.text, image=resolve_image(a.image), seconds=a.seconds)
    run(s, a.sub, reply_only=a.reply)


if __name__ == "__main__":
    main()
