#!/usr/bin/env python3
"""ocrlookup: select a screen region -> OCR (Apple Vision) -> look it up in a local database.

Usage:
  ocrlookup snap              select a screen region, recognize text, show the best match
  ocrlookup snap --clip       same as above + copy the answer to the clipboard
  ocrlookup text "..."        search for the given text (no OCR)
  ocrlookup image file.png    OCR an image file + search
  ocrlookup add               add an entry interactively
  ocrlookup import file.json  import a file with entries into the database
  ocrlookup list              list database entries

Database: every *.json file in the db/ directory (or $OCRLOOKUP_DB).
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_DIR = Path(os.environ.get("OCRLOOKUP_DB", HERE / "db"))
USER_DB = DB_DIR / "my_entries.json"
MIN_SCORE = 0.45


# ---------------------------------------------------------------- database

@dataclass
class Entry:
    id: str
    text: str            # text we search against (e.g. the question)
    answer: str          # what we show as the answer
    explanation: str = ""
    source: str = ""
    pairs: list | None = None   # "match" questions: [[left, right], ...]


# pair colors (terminal ANSI / overlay RGB) - same order in both
PAIR_ANSI = ["\033[38;5;117m", "\033[38;5;215m", "\033[38;5;156m", "\033[38;5;213m",
             "\033[38;5;228m", "\033[38;5;210m", "\033[38;5;123m"]
RESET = "\033[0m"


def pair_line(left: str, right: str) -> str:
    return f"● {left}  →  {right}"


def _entry_from_dict(d: dict, source: str, idx: int) -> Entry | None:
    text = d.get("text") or d.get("question") or d.get("q")
    if not text:
        return None
    pairs = d.get("pairs")
    # "Match" format: pairs = [[left, right], ...]
    if isinstance(pairs, list) and pairs:
        answer = "\n".join(pair_line(left, right) for left, right in pairs)
    # Quiz format: options + answer as a list of indices
    elif "options" in d and isinstance(d.get("answer"), list):
        opts = d["options"]
        answer = "\n".join(f"✔ {opts[i]}" for i in d["answer"] if 0 <= i < len(opts))
    else:
        answer = d.get("answer") or d.get("a") or ""
        if isinstance(answer, list):
            answer = "\n".join(map(str, answer))
    return Entry(
        id=str(d.get("id", f"{source}#{idx}")),
        text=text,
        answer=str(answer),
        explanation=d.get("explanation", ""),
        source=source,
        pairs=pairs if isinstance(pairs, list) and pairs else None,
    )


def load_db() -> list[Entry]:
    entries: list[Entry] = []
    if not DB_DIR.exists():
        return entries
    for f in sorted(DB_DIR.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            print(f"[!] Skipping {f.name}: invalid JSON ({e})", file=sys.stderr)
            continue
        if isinstance(data, dict):
            items = data.get("questions") or data.get("entries") or []
        else:
            items = data
        for i, d in enumerate(items):
            e = _entry_from_dict(d, f.name, i)
            if e:
                entries.append(e)
    return entries


def save_user_entry(text: str, answer: str, explanation: str = "") -> None:
    DB_DIR.mkdir(parents=True, exist_ok=True)
    data = {"entries": []}
    if USER_DB.exists():
        data = json.loads(USER_DB.read_text(encoding="utf-8"))
    n = len(data["entries"]) + 1
    data["entries"].append({"id": f"u{n:03d}", "text": text, "answer": answer, "explanation": explanation})
    USER_DB.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- matching

def normalize(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.replace("ł", "l")  # Polish "ł" has no Unicode decomposition
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def score(query: str, target: str) -> float:
    """0..1. Combines sequence similarity with word coverage, so it also works
    when you select only part of a question, or the question together with its answers."""
    q, t = normalize(query), normalize(target)
    if not q or not t:
        return 0.0
    qw, tw = set(q.split()), set(t.split())
    overlap = len(qw & tw)
    cover_t = overlap / len(tw)          # share of entry words present in the selection
    cover_q = overlap / len(qw)          # share of selection words present in the entry
    seq = difflib.SequenceMatcher(None, q, t, autojunk=False).ratio()
    # fragment: best match of the shorter text inside the longer one
    short, long_ = (q, t) if len(q) <= len(t) else (t, q)
    sm = difflib.SequenceMatcher(None, long_, short, autojunk=False)
    blocks = sum(b.size for b in sm.get_matching_blocks())
    partial = blocks / len(short)
    return max(seq, 0.5 * partial + 0.5 * max(cover_t, cover_q) * (0.6 + 0.4 * min(cover_t, cover_q) ** 0.5))


def search(query: str, entries: list[Entry], k: int = 3) -> list[tuple[float, Entry]]:
    ranked = sorted(((score(query, e.text), e) for e in entries), key=lambda x: x[0], reverse=True)
    return ranked[:k]


# ---------------------------------------------------------------- OCR

def _pad_to_aspect(img, max_ratio: float = 2.5):
    """Vision mixes up line order on very thin/long images (e.g. a single
    selected line). Pad with a white background to a sane aspect ratio."""
    import Quartz

    w, h = Quartz.CGImageGetWidth(img), Quartz.CGImageGetHeight(img)
    if w == 0 or h == 0 or max(w / h, h / w) <= max_ratio:
        return img
    nw, nh = (w, int(w / max_ratio)) if w > h else (int(h / max_ratio), h)
    cs = Quartz.CGColorSpaceCreateDeviceRGB()
    ctx = Quartz.CGBitmapContextCreate(None, nw, nh, 8, 0, cs, Quartz.kCGImageAlphaPremultipliedLast)
    Quartz.CGContextSetRGBFillColor(ctx, 1, 1, 1, 1)
    Quartz.CGContextFillRect(ctx, Quartz.CGRectMake(0, 0, nw, nh))
    # draw at the top/left edge
    Quartz.CGContextDrawImage(ctx, Quartz.CGRectMake(0, nh - h, w, h), img)
    return Quartz.CGBitmapContextCreateImage(ctx)


def ocr_image(path: str, langs: list[str]) -> str:
    import Quartz
    import Vision
    from Foundation import NSURL

    url = NSURL.fileURLWithPath_(path)
    src = Quartz.CGImageSourceCreateWithURL(url, None)
    if src is None:
        raise RuntimeError(f"Cannot open image: {path}")
    img = _pad_to_aspect(Quartz.CGImageSourceCreateImageAtIndex(src, 0, None))

    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    req.setUsesLanguageCorrection_(True)
    req.setRecognitionLanguages_(langs)
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(img, None)
    ok, err = handler.performRequests_error_([req], None)
    if not ok:
        raise RuntimeError(f"OCR error: {err}")
    lines = []
    for obs in req.results() or []:
        cand = obs.topCandidates_(1)
        if cand:
            lines.append(cand[0].string())
    return "\n".join(lines)


def capture_region() -> str | None:
    """Native macOS region selection (crosshair). Esc = cancel."""
    fd, path = tempfile.mkstemp(suffix=".png", prefix="ocrlookup_")
    os.close(fd)
    subprocess.run(["screencapture", "-i", "-x", path], check=False)
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        os.unlink(path)
        return None
    return path


# ---------------------------------------------------------------- output

def to_clipboard(text: str) -> None:
    subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=False)


def popup(title: str, body: str) -> None:
    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace('"', '\\"')
    script = f'display dialog "{esc(body)}" with title "{esc(title)}" buttons {{"OK"}} default button "OK"'
    subprocess.run(["osascript", "-e", script], check=False, capture_output=True)


UI = {"mode": None, "corner": "br", "seconds": 6.0, "opacity": 0.75}


def overlay(text: str, sub: str = "", pairs: list | None = None) -> None:
    """Launch the subtle overlay in a separate, detached process so that
    the Shortcuts action finishes immediately."""
    cmd = [sys.executable, str(HERE / "overlay.py"), "--text", text, "--sub", sub,
           "--corner", UI["corner"], "--seconds", str(UI["seconds"]), "--opacity", str(UI["opacity"])]
    if pairs:
        cmd += ["--pairs", json.dumps(pairs, ensure_ascii=False)]
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)


def show(text: str, sub: str, dialog_body: str, pairs: list | None = None) -> None:
    if UI["mode"] == "overlay":
        overlay(text, sub, pairs)
    elif UI["mode"] == "dialog":
        popup("OCR Lookup", dialog_body)


def report(query: str, entries: list[Entry], *, clip: bool, show_ocr: bool) -> int:
    if show_ocr:
        print("── Recognized text ───────────────────────")
        print(query.strip() or "(empty)")
        print()
    if not query.strip():
        msg = "No text recognized."
        print(msg)
        show("No text recognized", "", msg)
        return 1
    results = search(query, entries)
    if not results or results[0][0] < MIN_SCORE:
        best = f" (best score: {results[0][0]:.0%})" if results else ""
        msg = f"No matching entry in the database{best}."
        print(msg)
        if clip:
            to_clipboard(query)
            print("Recognized text copied to the clipboard.")
        sub = f"best score {results[0][0]:.0%}" if results else ""
        show("no match", sub, msg + "\n\nRecognized text:\n" + query[:400])
        return 2

    s, e = results[0]
    print(f"── Match {s:.0%}  [{e.source} / {e.id}] ──")
    print(e.text)
    print()
    if e.pairs and sys.stdout.isatty():
        for i, (left, right) in enumerate(e.pairs):
            color = PAIR_ANSI[i % len(PAIR_ANSI)]
            print(f"{color}● {left}{RESET}  →  {color}\033[1m{right}{RESET}")
    else:
        print(e.answer)
    if e.explanation:
        print(f"\nℹ {e.explanation}")
    others = [(sc, x) for sc, x in results[1:] if sc >= MIN_SCORE]
    if others:
        print("\nOther candidates:")
        for sc, x in others:
            print(f"  {sc:.0%}  {x.text[:90]}")
    if clip:
        to_clipboard(e.answer.replace("✔ ", ""))
    body = f"Match: {s:.0%}\n\n{e.text}\n\n{e.answer}"
    if e.explanation:
        body += f"\n\n{e.explanation}"
    q_short = e.text if len(e.text) <= 60 else e.text[:57].rstrip() + "…"
    show(e.answer.replace("✔ ", ""), f"{s:.0%} · {q_short}", body, e.pairs)
    return 0


# ---------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="ocrlookup", description="OCR a screen selection + search a local database.")
    p.add_argument("--langs", default="pl-PL,en-US", help="OCR languages (default: pl-PL,en-US)")
    sub = p.add_subparsers(dest="cmd", required=True)

    for name in ("snap", "image", "text"):
        sp = sub.add_parser(name)
        if name == "image":
            sp.add_argument("path")
        if name == "text":
            sp.add_argument("query")
        sp.add_argument("--clip", action="store_true", help="copy the answer to the clipboard")
        sp.add_argument("--gui", action="store_true", help="show the result in a subtle overlay in a screen corner")
        sp.add_argument("--dialog", action="store_true", help="show the result in a classic macOS dialog")
        sp.add_argument("--corner", default="br", choices=["br", "bl", "tr", "tl"],
                        help="overlay corner: br/bl/tr/tl (default: bottom right)")
        sp.add_argument("--seconds", type=float, default=6.0, help="how many seconds the overlay stays visible")
        sp.add_argument("--opacity", type=float, default=0.75, help="overlay opacity 0.1-1")
        sp.add_argument("--quiet", action="store_true", help="do not print the recognized text")
        sp.add_argument("--keep", action="store_true", help="keep the screenshot file")

    sub.add_parser("add")
    ip = sub.add_parser("import")
    ip.add_argument("path")
    sub.add_parser("list")
    lp = sub.add_parser("learn", help="study mode using questions in study/")
    lp.add_argument("--reset", action="store_true", help="reset progress")
    args = p.parse_args(argv)
    langs = [x.strip() for x in args.langs.split(",") if x.strip()]

    if args.cmd == "learn":
        import learn
        return learn.main(["--reset"] if args.reset else [])

    if args.cmd == "add":
        text = input("Text / question: ").strip()
        answer = input("Answer: ").strip()
        explanation = input("Explanation (optional): ").strip()
        if not text or not answer:
            print("Text and answer are required.")
            return 1
        save_user_entry(text, answer, explanation)
        print(f"Saved to {USER_DB}")
        return 0

    if args.cmd == "import":
        src = Path(args.path)
        json.loads(src.read_text(encoding="utf-8"))  # validate
        DB_DIR.mkdir(parents=True, exist_ok=True)
        dst = DB_DIR / src.name
        shutil.copyfile(src, dst)
        print(f"Imported to {dst}")
        return 0

    if getattr(args, "dialog", False):
        UI["mode"] = "dialog"
    elif getattr(args, "gui", False):
        UI["mode"] = "overlay"
    if UI["mode"]:
        UI.update(corner=args.corner, seconds=args.seconds, opacity=args.opacity)

    entries = load_db()

    if args.cmd == "list":
        for e in entries:
            print(f"[{e.source}/{e.id}] {e.text[:100]}")
        print(f"\nTotal: {len(entries)} entries in {DB_DIR}")
        return 0

    if not entries:
        print(f"The database is empty ({DB_DIR}). Add entries: ocrlookup add / ocrlookup import file.json")
        return 1

    if args.cmd == "text":
        return report(args.query, entries, clip=args.clip, show_ocr=False)

    if args.cmd == "image":
        query = ocr_image(str(Path(args.path).resolve()), langs)
        return report(query, entries, clip=args.clip, show_ocr=not args.quiet)

    # snap
    path = capture_region()
    if path is None:
        print("Cancelled.")
        return 1
    try:
        query = ocr_image(path, langs)
    finally:
        if args.keep:
            print(f"Screenshot: {path}")
        else:
            os.unlink(path)
    return report(query, entries, clip=args.clip, show_ocr=not args.quiet)


if __name__ == "__main__":
    sys.exit(main())
