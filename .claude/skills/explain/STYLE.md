# Style guide for the README and the docs

Two kinds of page, with different jobs. The wording rules in `SKILL.md` and the humanizer's list of tells apply to both.

## The README

The README answers five questions in the order a visitor asks them, on the first screen where it can: what this is, why it is worth a look, how to try it, where to read more, who looks after it.

- **First screen.** Name, one line saying what it does, status, one picture, then the way to try it. Nothing before the picture except the badges.
- **Length.** About 100 lines. A fact that fits on a docs page goes there, with a link.
- **Try it.** One command or one paste that works as written. No prerequisites list longer than a line.
- **One idea, one picture, one or two sentences.** The picture shows the idea. The sentences say it.
- **Badges.** Status, checks, licence. Nothing else.
- **Figures.** Each figure has its unit and a link to where it was measured. A limit is stated once, on the status page, and the README links to it.
- **Commands.** The few used every day. The rest are one link away.
- **Links.** Descriptive text (`How it works`), never `here`.
- **Ends with** status, contributing and licence.

## The docs pages

Each page has one purpose, taken from the four kinds in [Diátaxis](https://diataxis.fr/): a tutorial teaches by doing, a how-to guide finishes a task, a reference lists facts, an explanation gives the reasons. A page that mixes them is split.

| Page | Kind |
|---|---|
| `usage.md` | How-to and reference: each command, with its output |
| `index.md` | The landing page: one section per idea, text beside its table or above its picture |
| `design.md` | Explanation: the model and the reasons for it |
| `rules.md` | Reference: the exact rules, internals, risks and related work |
| `status.md` | Reference: what is built, measured and not verified |
| `scenarios.md` | Reference: each case, run both ways |
| `benchmarks.md` | Reference and method |
| `llms.txt` | How-to, written for an agent |

Rules for every page:

- **Open with what the page covers and who it is for**, in two sentences at most.
- **Headings state the point** and use sentence case. A task heading is an action (`Merge a branch`).
- **Instructions are imperative and in order.** One action to a step. Say what the reader should see when it worked.
- **Prose is third person.** Instructions may address the reader.
- **Present tense, active voice, short sentences.** Define a term once, at first use, in the reader's words. Use one word for one thing.
- **Code is copy-pasteable.** Each command sits in its own fenced block with a language tag (`bash`, `console`, `toml`). No `$` prompt in a block meant to be pasted. Show real output where output matters, and say where it was recorded.
- **Tables are for facts that compare.** Lists are for steps or parallel items. A sentence is for everything else.
- **Every picture has alt text** that says what it shows, and a light and a dark version.
- **Every claim is backed where it is made**: a figure with its source, or a link to a test, a run or a status section. Otherwise it is cut or marked not verified.
- **No filler words**: simply, just, easy, obviously, powerful, seamless.
- **Errors and refusals say what to do next**, with the exact command.
- **The layout does the furniture.** `docs/_layouts/default.html` adds heading links, copy buttons, previous and next links, the contents list (from `##` headings, so a page's sections start at `##`) and status badges (a table cell that reads `handled`, `flagged`, `same as Git` or `not handled`). Do not write these by hand.
- **A page about the tool does not narrate itself.** No "this page explains", no account of how it was written.

## Checking a change

Run the humanizer on the prose, then:

1. Does the README still answer the five questions in about 100 lines?
2. Does each page have one purpose?
3. Is every command block tagged, and every picture given alt text?
4. Is every figure sourced?
