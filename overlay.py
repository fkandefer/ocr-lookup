#!/usr/bin/env python3
"""Subtle overlay in a screen corner: semi-transparent text, never takes focus,
lets clicks through and fades out by itself after a few seconds.

Usage: overlay.py --text "..." [--sub "..."] [--seconds 6] [--corner br] [--opacity 0.7]
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
from pathlib import Path

import AppKit
from AppKit import (
    NSApplication, NSApplicationActivationPolicyAccessory, NSBackingStoreBuffered,
    NSColor, NSFont, NSMakeRect, NSPanel, NSScreen, NSShadow, NSTextField, NSView,
    NSWindowCollectionBehaviorCanJoinAllSpaces, NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowCollectionBehaviorStationary, NSWindowStyleMaskBorderless,
    NSWindowStyleMaskNonactivatingPanel,
)
import objc
import Quartz
from Foundation import NSObject, NSTimer

PIDFILE = Path(os.environ.get("TMPDIR", "/tmp")) / "ocrlookup_overlay.pid"
PAD = 14
MARGIN = 22
MAX_W = 420


def _kill_previous() -> None:
    try:
        pid = int(PIDFILE.read_text())
        if pid != os.getpid():
            os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError):
        pass
    PIDFILE.write_text(str(os.getpid()))


def _label(text: str, size: float, alpha: float, weight=AppKit.NSFontWeightRegular) -> NSTextField:
    tf = NSTextField.wrappingLabelWithString_(text)
    tf.setFont_(NSFont.systemFontOfSize_weight_(size, weight))
    tf.setTextColor_(NSColor.colorWithWhite_alpha_(1.0, alpha))
    tf.setDrawsBackground_(False)
    tf.setBezeled_(False)
    tf.setSelectable_(False)
    tf.setPreferredMaxLayoutWidth_(MAX_W - 2 * PAD)
    sh = NSShadow.alloc().init()
    sh.setShadowColor_(NSColor.colorWithWhite_alpha_(0.0, 0.6))
    sh.setShadowBlurRadius_(3.0)
    sh.setShadowOffset_((0, -1))
    tf.setShadow_(sh)
    return tf


# pair colors - same as in the terminal (ocrlookup.PAIR_ANSI)
PAIR_RGB = [(0.53, 0.84, 1.0), (1.0, 0.69, 0.37), (0.69, 1.0, 0.53), (1.0, 0.53, 1.0),
            (1.0, 1.0, 0.53), (1.0, 0.53, 0.53), (0.53, 1.0, 1.0)]


def _pair_label(left: str, right: str, rgb) -> NSTextField:
    tf = _label("", 13, 1.0)
    col = NSColor.colorWithRed_green_blue_alpha_(*rgb, 1.0)
    reg = NSFont.systemFontOfSize_weight_(12, AppKit.NSFontWeightRegular)
    bold = NSFont.systemFontOfSize_weight_(13, AppKit.NSFontWeightSemibold)
    s = AppKit.NSMutableAttributedString.alloc().init()
    for txt, font, c in (("● ", bold, col), (left, reg, col),
                         ("  →  ", reg, NSColor.colorWithWhite_alpha_(1.0, 0.7)), (right, bold, col)):
        s.appendAttributedString_(AppKit.NSAttributedString.alloc().initWithString_attributes_(
            txt, {AppKit.NSFontAttributeName: font, AppKit.NSForegroundColorAttributeName: c}))
    tf.setAttributedStringValue_(s)
    return tf


def build_window(text: str, sub: str, corner: str, opacity: float = 0.75, pairs=None):
    if pairs:
        labels = [_pair_label(left, right, PAIR_RGB[i % len(PAIR_RGB)]) for i, (left, right) in enumerate(pairs)]
    else:
        labels = [_label(text, 14, 0.92, AppKit.NSFontWeightMedium)]
    if sub:
        labels.append(_label(sub, 11, 0.6))

    sizes = [lb.fittingSize() for lb in labels]
    inner_w = min(MAX_W - 2 * PAD, max(s.width for s in sizes))
    gap = 6 if pairs else 4
    h = sum(s.height for s in sizes) + gap * (len(sizes) - 1) + 2 * PAD
    w = inner_w + 2 * PAD

    vis = NSScreen.mainScreen().visibleFrame()
    x = vis.origin.x + (MARGIN if "l" in corner else vis.size.width - w - MARGIN)
    y = vis.origin.y + (vis.size.height - h - MARGIN if "t" in corner else MARGIN)

    win = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(x, y, w, h),
        NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel,
        NSBackingStoreBuffered, False,
    )
    win.setOpaque_(False)
    win.setBackgroundColor_(NSColor.clearColor())
    win.setHasShadow_(False)
    win.setIgnoresMouseEvents_(True)
    win.setLevel_(AppKit.NSStatusWindowLevel)
    win.setCollectionBehavior_(
        NSWindowCollectionBehaviorCanJoinAllSpaces
        | NSWindowCollectionBehaviorFullScreenAuxiliary
        | NSWindowCollectionBehaviorStationary
    )

    bg = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, w, h))
    bg.setWantsLayer_(True)
    bg.layer().setCornerRadius_(10.0)
    bg.layer().setBackgroundColor_(Quartz.CGColorCreateGenericGray(0.08, 0.38))
    win.setContentView_(bg)

    top = h - PAD
    for lb, s in zip(labels, sizes):
        top -= s.height
        lb.setFrame_(NSMakeRect(PAD, top, inner_w, s.height))
        bg.addSubview_(lb)
        top -= gap

    win.setAlphaValue_(0.0)
    return win


class Controller(NSObject):
    def initWithWindow_seconds_opacity_(self, win, seconds, opacity):
        self = self.init()
        self.win = win
        self.seconds = seconds
        self.opacity = opacity
        return self

    @objc.python_method
    def start(self):
        self.win.orderFrontRegardless()
        self.fade(self.opacity, 0.35)
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            self.seconds, self, "fadeOut:", None, False)

    @objc.python_method
    def fade(self, alpha, dur):
        AppKit.NSAnimationContext.beginGrouping()
        AppKit.NSAnimationContext.currentContext().setDuration_(dur)
        self.win.animator().setAlphaValue_(alpha)
        AppKit.NSAnimationContext.endGrouping()

    def fadeOut_(self, _):
        self.fade(0.0, 0.8)
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            0.9, self, "quit:", None, False)

    def quit_(self, _):
        try:
            if PIDFILE.read_text() == str(os.getpid()):
                PIDFILE.unlink()
        except OSError:
            pass
        NSApplication.sharedApplication().terminate_(None)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--text", required=True)
    p.add_argument("--sub", default="")
    p.add_argument("--seconds", type=float, default=6.0)
    p.add_argument("--corner", default="br", choices=["br", "bl", "tr", "tl"])
    p.add_argument("--opacity", type=float, default=0.75)
    p.add_argument("--pairs", help='JSON: [["left","right"], ...] - a "match" question')
    p.add_argument("--render", help="instead of showing, save a PNG preview (testing)")
    a = p.parse_args()

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    opacity = max(0.1, min(1.0, a.opacity))
    pairs = json.loads(a.pairs) if a.pairs else None
    win = build_window(a.text, a.sub, a.corner, opacity, pairs)

    if a.render:
        v = win.contentView()
        rep = v.bitmapImageRepForCachingDisplayInRect_(v.bounds())
        v.cacheDisplayInRect_toBitmapImageRep_(v.bounds(), rep)
        rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, None).writeToFile_atomically_(a.render, True)
        return 0

    _kill_previous()
    ctl = Controller.alloc().initWithWindow_seconds_opacity_(win, a.seconds, opacity)
    ctl.start()
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
