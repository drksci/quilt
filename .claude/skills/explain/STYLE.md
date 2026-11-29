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
| `README.md` | The landing page: one section per idea, text beside its table or above its picture |
| `intro.md` | Explanation: what quilt is, and the root philosophy and paradigms every layer inherits |
| `vocabulary.md` | Reference: every term, in Git's words first |
| `examples/README.md`, `layers/README.md` | A section's front page: what it holds, then a card or a band for each page |
| `examples/NAME.md` | Explanation told as a story: one use case from a recorded run, from the scene to the result |
| `layers/NAME.md` | Explanation and reference: one layer of the architecture |
| `usage.md` | How-to and reference: each command, with its output |
| `design.md` | Explanation: one request followed through the seven steps |
| `rules.md` | Reference: the exact rules, internals, risks and related work |
| `status.md` | Reference: what is built, measured and not verified |
| `scenarios.md` | Reference: each case, run both ways |
| `benchmarks.md` | Reference and method |
| `llms.txt` | How-to, written for an agent |

### The site

GitHub Pages serves `docs/` from `main` as it is (`.nojekyll`). `docs/index.html` loads [docsify](https://docsify.js.org/), which draws each Markdown page in the browser: there is no build. `docs/theme.css` sets the pages as GitHub sets a repository and its rendered Markdown, using only the variables in `pages/tokens.css`. `docs/quilt.js` adds what docsify lacks: a bar along the top (the name, the four sections, search, Replays and GitHub), "On this page" on the right of a wide screen, GitHub's `> [!NOTE]` alerts, a copy button on code blocks, status badges (a table cell that reads `handled`, `flagged`, `same as Git`, `not handled`, `built`, `not built`, `not verified` or `pending`), previous and next links in the sidebar's order, and an edit link. Do not write these by hand. `_sidebar.md` is the order of the site. `tests/test_docs.py` checks every page, link, anchor and picture.

- **Names are one plain word.** A use case is `examples/helper.md`, not `examples/wordpress-script-helper.md`; a layer is `layers/merging.md`.
- **Links are relative `.md` links** (`[Status](status.md#not-verified)`). In raw HTML, use the route: `href="#/status?id=not-verified"`.
- **Pictures in raw HTML are relative to `docs/`** (`img/…`), whichever folder the page is in.
- **A layer page** has, in order: a trail back to Layers, a one-paragraph overview, Philosophy (the root principles it leans on, then its own), Paradigms, then one `##` per part with an example, the source file, the tests and a link to the exact rule. What is not written yet goes in a `<div class="pending">` at the end, never in the middle.
- **A use case** sets the scene before the run: what the project is, what was asked, why it is a fair test, then the run both ways, what happened in a table, and what it does not show.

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
- **A page about the tool does not narrate itself.** No "this page explains", no account of how it was written.

## Checking a change

Run the humanizer on the prose, then:

1. Does the README still answer the five questions in about 100 lines?
2. Does each page have one purpose?
3. Is every command block tagged, and every picture given alt text?
4. Is every figure sourced?
