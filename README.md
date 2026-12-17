# ocrlookup

**English** | [Polski](README.pl.md)

An answer helper for macOS. Press a keyboard shortcut and drag over part of the screen, for example a quiz question. The tool recognizes the text (OCR), finds the closest question in your local database and shows the answer in a small, semi-transparent overlay in the bottom-right corner of the screen.

- OCR runs offline, using Apple Vision built into macOS (English and Polish).
- Matching is fuzzy. It works when you select only part of a question, when OCR makes mistakes, or when you select the question together with its answer options.
- The overlay never takes focus, lets clicks through and fades out by itself after a few seconds.
- "Match" questions are shown as color-coded `left → right` pairs.

The question database is **not part of this repository**. You create your own in the `db/` directory (see below).

## Requirements

- macOS (tested on macOS 26)
- Python 3.10+ (`python3`)

## Installation

```sh
git clone https://github.com/fkandefer/ocr-lookup.git
cd ocr-lookup
./setup.sh
```

`setup.sh` creates a `.venv` environment, installs the dependencies (`pyobjc`: Cocoa, Quartz, Vision) and creates an empty `db/` directory.

## How it works

1. `screencapture -i` (the standard macOS crosshair) takes a screenshot of the selected area. Esc cancels.
2. Apple Vision (`VNRecognizeTextRequest`) recognizes the text in the screenshot.
3. The recognized text is compared with every question in `db/*.json`. The score combines string similarity (`difflib`) with word coverage. Results below 45% are rejected (`MIN_SCORE` in `ocrlookup.py`).
4. The best answer goes to the terminal, to the overlay (`overlay.py`, AppKit) and optionally to the clipboard.

## Commands

```sh
./ocrlookup snap                    # select a screen area, result in the terminal
./ocrlookup snap --gui --clip       # result in the corner overlay + answer on the clipboard
./ocrlookup text "question fragment" # search without OCR
./ocrlookup image screenshot.png    # OCR an image file
./ocrlookup add                     # add an entry interactively (db/my_entries.json)
./ocrlookup import file.json        # copy a question file into db/
./ocrlookup list                    # list all entries
./ocrlookup learn                   # study mode using questions in study/
```

Options:

| option | meaning |
|---|---|
| `--gui` | show the result in an overlay in a screen corner |
| `--corner br\|bl\|tr\|tl` | screen corner (default `br`, bottom right) |
| `--seconds 6` | how long the overlay stays visible |
| `--opacity 0.75` | overlay opacity (0.1–1) |
| `--dialog` | a classic dialog with the full question and explanation instead of the overlay |
| `--clip` | copy the answer to the clipboard |
| `--quiet` | do not print the recognized text |
| `--keep` | keep the screenshot file |
| `--langs pl-PL,en-US` | OCR languages (put it before the command) |

## Adding your own database

Every `db/*.json` file is loaded automatically. Point to a different directory with `OCRLOOKUP_DB=/path`. One file can mix question types.

**Multiple-choice questions** (`answer` holds the indices of the correct options, counted from 0):

```json
{
  "questions": [
    {
      "id": "q01",
      "text": "Which protocol provides reliable, ordered delivery of data?",
      "options": ["UDP", "TCP", "ICMP", "ARP"],
      "answer": [1],
      "explanation": "TCP is connection-oriented."
    }
  ]
}
```

**"Match" questions** (each pair gets its own color in the overlay):

```json
{
  "questions": [
    {
      "id": "m01",
      "text": "Match the commonly used ports with the corresponding service.",
      "pairs": [["SMTP", "25"], ["Telnet", "23"], ["DNS", "53"], ["HTTPS", "443"]]
    }
  ]
}
```

**Plain question–answer entries:**

```json
{ "entries": [ { "text": "the question", "answer": "the answer", "explanation": "optional" } ] }
```

Instead of `text` you can use `question` or `q`, and instead of `answer` you can use `a`. You can also add a single entry with `./ocrlookup add`, or a ready-made file with `./ocrlookup import file.json`.

Tip: put the full question in `text`, exactly as it appears on screen. Matches then usually score above 90%.

## Keyboard shortcut (Shortcuts app)

1. Open the **Shortcuts** app and create a new shortcut, e.g. "OCR Lookup".
2. Add a **Run Shell Script** action with this script (adjust the path to where you cloned the repo):
   ```sh
   ~/ocr-lookup/ocrlookup snap --gui --clip --quiet
   ```
   Set the shell to `zsh` and "Pass Input" to "to stdin".
3. In the shortcut details (the ⓘ icon) choose **Add Keyboard Shortcut** and press e.g. ⌃⌥O.
4. On first run macOS asks for the **Screen Recording** permission: *System Settings → Privacy & Security → Screen Recording*. Turn it on for **Shortcuts** (or for Terminal if you run the tool from the terminal). You may need to restart Shortcuts afterwards.
5. Shortcuts may also ask you to allow scripts: *Shortcuts → Settings → Advanced → Allow Running Scripts*.

From now on: press ⌃⌥O, select a question and a moment later the answer appears in the bottom-right corner (and its text is on the clipboard).

For another corner or a longer display time, append e.g. `--corner tr --seconds 10 --opacity 0.5`.

## Files

| file | purpose |
|---|---|
| `ocrlookup` | launcher that runs the program in `.venv` |
| `ocrlookup.py` | screenshot, OCR, database, matching, CLI |
| `overlay.py` | the corner overlay (AppKit) |
| `learn.py` | study mode (Leitner box system) using files in `study/` |
| `setup.sh` | dependency installation |
