#!/usr/bin/env python3
"""Study mode: draws questions from study/*.json, checks your answers and
brings back the ones you get wrong more often (Leitner box system).

Same file format as in db/:
  {"questions": [{"id": "...", "text": "...", "options": [...], "answer": [1, 2], "explanation": "..."}]}
Questions without "options" work as flashcards: Enter reveals the answer ("answer" as text),
then you grade yourself.
"""
from __future__ import annotations

import json
import os
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STUDY_DIR = Path(os.environ.get("OCRLOOKUP_STUDY", HERE / "study"))
PROGRESS = STUDY_DIR / ".progress.json"
BOXES = 5                      # box 0 = not known, 4 = mastered
WEIGHTS = [16, 8, 4, 2, 1]     # how often questions from each box are drawn
LETTERS = "ABCDEFGHIJ"

GREEN, RED, DIM, BOLD, RESET = "\033[32m", "\033[31m", "\033[2m", "\033[1m", "\033[0m"


def load_questions() -> list[dict]:
    qs = []
    for f in sorted(STUDY_DIR.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        items = data
        if isinstance(data, dict):
            items = data.get("questions") or data.get("entries") or []
        for i, q in enumerate(items):
            if q.get("text"):
                q = dict(q)
                q["_key"] = f"{f.stem}/{q.get('id', i)}"
                qs.append(q)
    return qs


def load_progress() -> dict:
    try:
        return json.loads(PROGRESS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_progress(p: dict) -> None:
    PROGRESS.write_text(json.dumps(p, indent=1), encoding="utf-8")


def pick(qs: list[dict], prog: dict, last: str | None) -> dict:
    pool = [q for q in qs if q["_key"] != last] or qs
    w = [WEIGHTS[prog.get(q["_key"], 0)] for q in pool]
    return random.choices(pool, weights=w, k=1)[0]


def ask_choice(q: dict) -> bool | None:
    opts = q["options"]
    order = list(range(len(opts)))
    random.shuffle(order)              # shuffle so you learn the content, not the position
    correct = {order.index(i) for i in q.get("answer", [])}
    need = len(correct)
    print(f"\n{BOLD}{q['text']}{RESET}")
    for n, i in enumerate(order):
        print(f"  {LETTERS[n]}) {opts[i]}")
    hint = f"pick {need} letters, e.g. AC" if need > 1 else "pick a letter"
    raw = input(f"{DIM}({hint}, q = quit){RESET} > ").strip().upper()
    if raw == "Q":
        return None
    chosen = {LETTERS.index(c) for c in raw if c in LETTERS[:len(opts)]}
    ok = chosen == correct
    print((f"{GREEN}✔ Correct!{RESET}" if ok else f"{RED}✘ Wrong.{RESET}") + " Correct answer:")
    for n in sorted(correct):
        print(f"  {GREEN}{LETTERS[n]}) {opts[order[n]]}{RESET}")
    return ok


def ask_card(q: dict) -> bool | None:
    print(f"\n{BOLD}{q['text']}{RESET}")
    if input(f"{DIM}(Enter = show answer, q = quit){RESET} ").strip().lower() == "q":
        return None
    ans = q.get("answer", "")
    print(f"{GREEN}{ans if isinstance(ans, str) else ', '.join(map(str, ans))}{RESET}")
    while True:
        reply = input(f"{DIM}Did you know it? (y/n){RESET} > ").strip().lower()
        if reply in ("y", "n"):
            return reply == "y"
        if reply == "q":
            return None


def stats(qs: list[dict], prog: dict) -> str:
    counts = [0] * BOXES
    for q in qs:
        counts[prog.get(q["_key"], 0)] += 1
    mastered = counts[-1]
    return f"mastered {mastered}/{len(qs)}  |  boxes 0→4: " + " ".join(map(str, counts))


def main(argv: list[str]) -> int:
    if "--reset" in argv:
        PROGRESS.unlink(missing_ok=True)
        print("Progress reset.")
        return 0
    STUDY_DIR.mkdir(exist_ok=True)
    qs = load_questions()
    if not qs:
        print(f"No questions in {STUDY_DIR}. Put *.json question files there.")
        return 1
    prog = load_progress()
    print(f"{len(qs)} questions. {stats(qs, prog)}")
    last, done, good = None, 0, 0
    try:
        while True:
            q = pick(qs, prog, last)
            last = q["_key"]
            ok = ask_choice(q) if q.get("options") else ask_card(q)
            if ok is None:
                break
            box = prog.get(q["_key"], 0)
            prog[q["_key"]] = min(box + 1, BOXES - 1) if ok else 0
            save_progress(prog)
            done += 1
            good += ok
            if q.get("explanation"):
                print(f"{DIM}ℹ {q['explanation']}{RESET}")
            print(f"{DIM}[{good}/{done} this session · {stats(qs, prog)}]{RESET}")
    except (KeyboardInterrupt, EOFError):
        print()
    print(f"\nSession: {good}/{done} correct. {stats(qs, prog)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
