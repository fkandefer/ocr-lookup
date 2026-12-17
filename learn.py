#!/usr/bin/env python3
"""Tryb nauki: losuje pytania z study/*.json, sprawdza odpowiedzi i częściej
wraca do tych, na których się mylisz (system pudełek Leitnera).

Format plików taki sam jak w db/:
  {"questions": [{"id": "...", "text": "...", "options": [...], "answer": [1, 2], "explanation": "..."}]}
Pytania bez "options" działają jak fiszki: Enter odsłania odpowiedź ("answer" jako tekst),
a potem sam oceniasz, czy umiałeś.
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
BOXES = 5                      # pudełko 0 = nie umiesz, 4 = opanowane
WEIGHTS = [16, 8, 4, 2, 1]     # jak często losować pytania z danego pudełka
LETTERS = "ABCDEFGHIJ"

G, R, DIM, B, X = "\033[32m", "\033[31m", "\033[2m", "\033[1m", "\033[0m"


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
    random.shuffle(order)              # tasujemy, żeby uczyć się treści, a nie pozycji
    correct = {order.index(i) for i in q.get("answer", [])}
    need = len(correct)
    print(f"\n{B}{q['text']}{X}")
    for n, i in enumerate(order):
        print(f"  {LETTERS[n]}) {opts[i]}")
    hint = f"wybierz {need} litery, np. AC" if need > 1 else "wybierz literę"
    raw = input(f"{DIM}({hint}, q = koniec){X} > ").strip().upper()
    if raw == "Q":
        return None
    chosen = {LETTERS.index(c) for c in raw if c in LETTERS[:len(opts)]}
    ok = chosen == correct
    print((f"{G}✔ Dobrze!{X}" if ok else f"{R}✘ Źle.{X}") + " Poprawne:")
    for n in sorted(correct):
        print(f"  {G}{LETTERS[n]}) {opts[order[n]]}{X}")
    return ok


def ask_card(q: dict) -> bool | None:
    print(f"\n{B}{q['text']}{X}")
    if input(f"{DIM}(Enter = pokaż odpowiedź, q = koniec){X} ").strip().lower() == "q":
        return None
    ans = q.get("answer", "")
    print(f"{G}{ans if isinstance(ans, str) else ', '.join(map(str, ans))}{X}")
    while True:
        r = input(f"{DIM}Umiałeś? (t/n){X} > ").strip().lower()
        if r in ("t", "n"):
            return r == "t"
        if r == "q":
            return None


def stats(qs: list[dict], prog: dict) -> str:
    counts = [0] * BOXES
    for q in qs:
        counts[prog.get(q["_key"], 0)] += 1
    mastered = counts[-1]
    return f"opanowane {mastered}/{len(qs)}  |  pudełka 0→4: " + " ".join(map(str, counts))


def main(argv: list[str]) -> int:
    if "--reset" in argv:
        PROGRESS.unlink(missing_ok=True)
        print("Postęp wyzerowany.")
        return 0
    STUDY_DIR.mkdir(exist_ok=True)
    qs = load_questions()
    if not qs:
        print(f"Brak pytań w {STUDY_DIR}. Wrzuć tam pliki *.json z pytaniami.")
        return 1
    prog = load_progress()
    print(f"{len(qs)} pytań. {stats(qs, prog)}")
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
                print(f"{DIM}ℹ {q['explanation']}{X}")
            print(f"{DIM}[{good}/{done} w tej sesji · {stats(qs, prog)}]{X}")
    except (KeyboardInterrupt, EOFError):
        print()
    print(f"\nSesja: {good}/{done} poprawnych. {stats(qs, prog)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
