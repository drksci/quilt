---
name: explain
description: How this project explains itself, in pictures and in words. Use it whenever you write or change the README, anything under docs/, the replay page, a diagram, a chart, an animation, a recording, a caption or an error message, and whenever someone says something is confusing, noisy, dull, abstract or hard to follow. It holds the one colour palette, the rules for diagrams and motion, and the rules for plain language. Read it before drawing or writing, not after.
---

# Explaining quilt

A reader arrives knowing Git and nothing about quilt. They give the page a few seconds. Everything here serves one aim: after those seconds they can say what quilt does differently, and they believe it because they saw something real.

Two habits do most of the work. Show the real thing, not a symbol for it. And remove whatever the reader did not need.

README and docs pages have their own rules, in [STYLE.md](STYLE.md). Read it with this file when you write one.

## Words

Write for someone smart who is in a hurry.

- **Say what it is before how it works.** "A view is the repository as one branch has it" comes before overlay mounts.
- **Use the reader's words.** They say file, function, branch, merge, test. Use a quilt word (patch, view, plan) only after one sentence has said what it is in theirs. Where a Git user first meets "patch", say once that here it is a piece of the change, not a diff file.
- **One idea to a sentence, and make it concrete.** "Two agents that add a line to the same changelog will conflict" beats "contention on shared surfaces".
- **Give the number, its unit, and what was measured.** "59 s with three conflicts, against 23 s with none" beats "much faster".
- **Say a limit once, in the place for limits.** `docs/status.md` holds what is unbuilt and unverified. The README does not repeat it; it carries a status badge and a link. A reader who meets a caveat in every paragraph stops reading.
- **Headings state the point.** "Bodies merge at once, signatures are checked", not "Merge semantics".
- **No selling.** No "powerful", "seamless", "elegant", "robust". No slogans in threes. No "not X, but Y" when "Y" alone says it. If a sentence would survive in an advertisement, rewrite it as a fact.
- Third person, Australian English, as `AGENTS.md` requires.
- An error message says what happened and what to do next, with the exact command.

Read a draft aloud. Anything you would skip when explaining it to a colleague at their desk, cut.

## Pictures

A picture earns its place when it shows something a sentence cannot: a shape, a sequence, a comparison.

- **One picture, one idea.** If the caption needs "and", it is two pictures. Put a heading above each that states the idea, and build them up in order so the last one is the result.
- **Draw real things.** `demo_helpers.py`, `def slugify()`, `CHANGES.rst`, `uv.lock`, `.venv/`, the actual command, the actual prompt. Never a box labelled "code" or "dependencies". Recognition is instant; abstraction has to be decoded.
- **Compare side by side, on one scale.** quilt on the left, the usual way on the right, same clock, same axis. A difference the reader can see needs no sentence to claim it.
- **Take it from data.** Every figure, console line and bar comes from the logged run in `docs/pages/results*.json`, drawn by a script. Nothing is typed in by hand, so nothing can drift from what happened. If a picture needs a fact the log lacks, add it to the log.
- **Label directly.** Put the name on the thing. A legend is for when that is impossible, and it sits next to what it explains.
- **Leave things out.** For each element ask what the reader loses without it. Axes, borders, a second metric, a fourth level of detail: if the answer is "nothing", remove it. Make secondary things smaller and quieter before adding a third weight of text.
- **A familiar frame helps.** A console looks like a console. A transcript looks like the agent's own app: the prompt in a bubble, the reply as plain text, tool use folded into one quiet line. A step quilt takes is one line with its own icon (dashed square: an open patch; solid square: merged; red: sent back) and the few lines of the file it changed.

## Motion

Motion is for time and change, and nothing else.

- Animate when order or duration is the point: a replay, a patch being filled, branches landing. A static idea gets a still picture.
- Replay at a speed that loops in about ten seconds. Say so when it is faster than life.
- The last frame is the whole picture. With motion off (`prefers-reduced-motion`) the picture is drawn complete and still, and nothing is lost.
- When several things happen at once, show them at once: four agents working are four consoles, which become one again when their work merges.

## Colour

There is one palette, in `scripts/tokens.py`. Every script imports it and the page links the CSS it writes. Do not write a hex value anywhere else. To change a colour, change it there and run `scripts/bench`, which redraws everything.

| Token | Means | Light | Dark |
|---|---|---|---|
| `model` | a turn of the model | `#8250df` | `#ab7df8` |
| `read` | reading and searching | `#9a6700` | `#bb8009` |
| `edit` | editing; and quilt itself in a comparison | `#0969da` | `#4493f8` |
| `run` | running a command; setting up; a worktree per agent in a comparison | `#bc4c00` | `#db6d28` |
| `merge` | merged, filled, done | `#1a7f37` | `#3fb950` |
| `bad` | a conflict, a refusal, a failing test | `#d1242f` | `#f85149` |
| `good` | a passing test | `#1a7f37` | `#3fb950` |
| `text`, `soft`, `grid`, `panel`, `surface` | the page | | |

- **The colours are GitHub's.** Surfaces, text, borders and the status colours are Primer's, so a picture or the page sits in a GitHub page as if it belonged there. Chrome is GitHub's: panels, cards, tables, footers, badges and links. What quilt itself does is drawn in quilt's own colours, the three threads of its mark, through the roles `quilt` (purple: a view, a patch, an agent's layer), `thread` (cyan: a patch being filled) and `stitch` (pink: the `quilt:patch` comment). A merged or refused result keeps GitHub's green or red.
- **A colour keeps its meaning.** Blue is always editing or quilt. Red is always something that went wrong. A reader learns the code once.
- **Colour is for data.** Text is `text` or `soft`. The exceptions are a status word (`merged`, `CONFLICT`) and white text on a filled mark.
- **Bright, not grey.** Grey is for structure: gridlines, panels, secondary text. Nothing that carries meaning is grey, because grey reads as "unimportant" and the eye skips it.
- **No gradients.** Fills are flat. Where depth has to show, as in the strip of agent time under a transcript, use one colour with lighter steps, and an outline for what has not happened yet.
- **Never colour alone.** Wherever two colours meet, a label or an icon says which is which. The four colours that sit side by side in charts (`model`, `read`, `edit`, `run`) pass the colour-vision checks in both modes in that order. `merge`, `bad` and `good` are status colours: a red and a green that some readers cannot tell apart, so each always comes with its word and its icon.
- **Follow the reader's theme.** Every picture has a light and a dark version, with no background of its own, referenced from Markdown with `<picture>` and `prefers-color-scheme`. The page uses the same tokens through `tokens.css`.

## Names

A name on screen is a word GitHub itself already shows on a pull request, so there is nothing to learn: **assign** a task, **merge** a branch, a branch is **out of date** and its agent **updates** it, **checks** run, a merge has **conflicts**. A **patch** is a function with its final signature and a stand-in body, marked in the source by a `quilt:patch` comment; an agent **fills** its patch by replacing the stand-in and removing the marker. A patch is tracked by its marker, so it survives a rename or a move. The word comes from a patchwork quilt, not from a diff file. Do not coin words (no "split", "claim", "land"), no joined names, and no branch names where "Agent 2" will do. The one alias this gives the commands is `git quilt assign` for `lock`.

## Layout

Rows that sit together share one grid. In a transcript every row has the same columns in the same places: who or what acted (a chip), what it acted on, how it ended (a badge), and a note that is cut with an ellipsis if it runs long. Rows have one height. Nothing is placed by eye. An icon beside text takes its size from the text (1.25em) and sits on its middle; chips, badges and tabs share one height and one text size.

## Controls

How something ended is a badge: a word on a light tint of its colour (`merged`, `conflict`), in the manner of shadcn's Badge. Status colours are light and clear, never heavy or dark.


A button, a slider, a toggle, a card: take the look and the behaviour from an established kit, shadcn/ui first, then Tailwind's defaults, and write it in the page's plain CSS with the tokens. The playback row is shadcn's ghost icon button and Slider. Do not invent a control or an interaction when a known one fits. Where nothing fits and something new seems needed, ask the owner before building it.

## Icons

There is one set of icons, beside the colours in `scripts/tokens.py`, written to `docs/pages/icons.svg` (and the quilt mark alone to `docs/pages/logo.svg`). Use one with `<svg><use href="icons.svg#name"/></svg>`. Each takes the colour of the text around it, so give it the role's colour from the table above. Do not draw a new icon in a page or a script; add it to the set.

| Icon | Means | Usual colour |
|---|---|---|
| `quilt` | quilt itself: three branches as threads that twist together and part again | its own (pink, purple, cyan; used nowhere else) |
| `plan` | quilt lays a request out as tasks, each a patch: one knot fanning to three open, dashed ones | `edit` |
| `assign` | a patch given to one agent | `edit` |
| `join` | quilt merges a branch with no checks needed: two threads into one knot | `merge` |
| `tested` | quilt merges after the checks ran: the same, with the new knot ringed | `merge` |
| `hole` | an open patch: a signature whose body is still a stand-in | `edit` |
| `patch` | a patch that has been filled | `merge` |
| `branch` | a branch, or the main line | `edit` |
| `merge` | merged without running tests | `merge` |
| `check` | the tests ran | `merge`, or `good` beside "tests pass" |
| `update` | an agent brings an out-of-date branch up to date; not an error | `edit` |
| `conflict` | two changes that cannot both stand | `bad` |
| `agent` | an agent | `model`, or `run` while it works |

What quilt does has its own symbols, drawn as Git draws a branch or a merge: knots on threads, a dashed open knot for an open patch. On a dashed stand-in, show its `quilt:patch` marker. A step quilt takes is said in one plain line beside its symbol: "fill-clamp merged into helpers", "no tests needed". The tool's own messages use the same words.

## Where things are

| What | Made by | Lands in |
|---|---|---|
| Results of a run, every step and turn | `scripts/bench` | `docs/pages/results.json`, `results-live.json` |
| The palette as CSS | `scripts/tokens.py` | `docs/pages/tokens.css` |
| README recording: two consoles on one clock | `scripts/demo_split.py` | `docs/img/demo-{light,dark}.svg` |
| README diagrams: topology, the patches, the agents' views, what merges, the conflicts and breaks a worktree each runs into, a patch that moves | `scripts/demo_topology.py` | `docs/img/{topology,patches,views,bodies,conflict,breaks,tracked}-{light,dark}.svg` |
| Console pictures from real `git quilt` output: `status` with an overlap, and a lock | `scripts/demo_console.py` | `docs/img/{inflight,locks}-{light,dark}.svg` |
| README and docs chart of disk added on each WordPress change | `scripts/demo_topology.py` | `docs/img/wpdisk-{light,dark}.svg` |
| README summary of all scenarios | `scripts/bench_report.py` | `docs/img/summary-{light,dark}.svg` |
| Replays, files, flame graphs, totals | the page itself, in the browser | `docs/pages/index.html` |

The page draws from the JSON when it loads, so new results need no regeneration there. Only the README's pictures are files, because a README cannot run a script.

## Check for stock design tells

Machine-made pages share a look: tracked capitals above every heading, pill shapes, monospace on everything, gradients, a stat banner. Two outside checkers catch these. Neither is vendored here; fetch them into a scratch directory and read them before running.

```bash
node kill-ai-slop/skill/scripts/scan.mjs docs/pages        # yetone/kill-ai-slop: reads the source, edits nothing
node design-slop-cop/check.js http://localhost:8000/        # AdrianKrebs/design-slop-cop: loads the served page
```

Treat each hit as a lead to confirm by looking, as the first tool itself says. Fix what is real. Where a flagged choice is deliberate (this page replays terminal sessions, so commands and code are in monospace), mark the line `deslop-ignore` with the reason. The page currently has no hits from the first and scores 0 of 14 on the second.

## Before you commit

Look at it. Render every picture you touched in light and in dark, and the page at a phone's width, and read what a stranger would read.

1. Can each picture's idea be said in one short sentence, and does its heading say it?
2. Is every name on screen something real from the run?
3. Is anything on screen that no one would miss?
4. Does every colour mean what the table says?
5. Is it complete with motion switched off?
6. Do the words pass the read-aloud test, and are the limits in `docs/status.md` and not here?
