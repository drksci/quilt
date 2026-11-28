# Changelog

## Unreleased

- Added `git quilt survey`, which measures collisions in a repository's history by file, by unit and under a rule per kind of shared surface (code, list, derived, opaque), the shape of each commit, and how often a later commit uses a unit an earlier one added.
- Fixed the coverage figure in `survey`: a file with a grammar but no named unit (Markdown, TOML) no longer counts as split into units. On flask the figure moves from 93.6% to 49.5%.
- `survey` finds units with a tree-sitter query, not a walk from Python.
- Added `git quilt switch BRANCH` and `git quilt run BRANCH -- COMMAND`: a shell or a command on an ordinary branch, in a private view of the repository made as an overlay mount, a copy-on-write clone or a plain copy, with recorded paths rewritten in the last two. `--from` starts a branch from another. What the command writes is committed to the branch when it ends. `git quilt clean` deletes a view.
- Added `git quilt merge`, and `run --merge`. A branch merges into the branch it was started from. Where no signature changed on either side it merges without a check; otherwise the repository's check is run on the result first. A conflicting list file is merged as the union of both sides.
- Added `git quilt plan`, which runs a plan file as a fixed procedure: declare holes, reserve them, fill them in parallel, merge the fills, merge the plan. A fill that changes a signature changes the plan: it merges first and the fills that use it are run again with a note. A hole left unfilled stops the plan.
- Added `git quilt status`, which draws the branches in flight, marks where two overlap and whether they collide, and lists holes and what a person has locked.
- Added locks as refs with `git quilt lock`, `locks` and `unlock`: a person's lock stops a branch that changes it from merging, and `--for` reserves units for the branch that will fill them.
- Added `git quilt init`, a first look at a repository that writes nothing, and `git quilt brief`, a briefing for an agent built from what the repository already has.
- Added `git quilt mcp`, which serves quilt as tools for an agent over the Model Context Protocol.
- Added `docs/agents.md`, a page an agent can be pointed at to start using quilt.
- Added `scripts/bench`, which runs four scenarios on flask with a worktree per agent and with quilt, with scripted or real agents, and writes the results as JSON. `docs/pages/` draws the summary and replays of every step from that JSON. `scripts/demo_split.py` draws the README's two-console recording from that log, and `scripts/demo_topology.py` its three diagrams. Added `scripts/bench-setup` and `scripts/measure-view`.
- Rewrote the design around snapshot isolation, holes and plugs, with the platform facts and related work checked against their sources.
- `scripts/bench` takes `--agent`, `--model`, `--harness` and `--scenario`, records every turn of every agent with its tokens and tool calls, and stamps results with the versions that produced them.
- The README's recording is two consoles on one clock, quilt beside a worktree per agent, drawn from the benchmark's log by `scripts/demo_split.py`.
- Added `docs/llms.txt`, which an agent is pointed at, and `docs/usage.md` for people. They replace `docs/agents.md`.
- The replay page is rebuilt around the transcript: the set-up, then what each agent was told, did and said, shown as a terminal agent shows it, with a status line, the files as they change, and a flame graph of agent time. It follows the reader's light or dark theme.
- The benchmark records the watched files after every merge, including a conflict as it sat on disk, retries a workspace that Git failed to make, and writes results after every scenario.
- The README recording splits into one console per agent while they work, and its footer is a flame graph.
- Added `scripts/tokens.py`, the one palette every picture and the page use, and `.claude/skills/explain/`, the rules for explaining quilt in pictures and words.
- The replay page opens each column with its starting conditions (repository, tool, agents, harness, prompt) and goes straight into the sequence. Its top row is a Scenario and Benchmark menu, with one slim playback row. Checked with two outside design checkers: no findings from one, 0 of 14 patterns on the other.

- The replay page reads like the agent's own app: each prompt is a bubble, each reply plain text, and an agent's tool use is one folded line. A step quilt takes is one line with an icon and the lines of the file it changed; a conflicting `git merge` shows the conflict. Each column starts with two lines of conditions.
- The replay page picks a scenario from four cards, each saying what the agents were asked, where in which repository, and how both ways ended.
- On the replay page a step that changes a file is open while it happens, showing file, function and where it went with the changed lines, and folds to one line afterwards. Selecting the line opens it again.
- The scenario cards on the replay page lead with the repository and describe the change being made.
- On the replay page the scenario cards only set the scene, the columns are named `quilt` and `git worktree`, and each column header shows main and every agent as a screen that lights up while it works and can be selected to follow it.
- `git quilt merge` says what happened in one plain line: `Merged 'x' into main as 1a2b3c4d. No tests needed: no signature changed.` or `Tests passed first (`pytest`): it changes clamp().`
- Added one set of icons beside the colour tokens (`scripts/tokens.py` writes `docs/pages/icons.svg` and `logo.svg`): the quilt mark, hole, patch, branch, merge, check, back, conflict, agent. The replay page uses them for quilt's steps, the agents in each header and a status line under each transcript. The page now shows only the run with real agents; the scripted run stays at `#scripted`.
- On the replay page a prompt is one line in the shared view and the whole message when its agent is followed; turns ease in, a reply is typed out, and playback starts at 2×.
- On the replay page one turn of an agent is one line that shows what it is doing and then what it said; selecting it shows the prompt, the tools and the whole reply. Each column header is one line. The `git worktree` column shows only Git commands.
- The playback row on the replay page follows shadcn/ui: a ghost icon button, its slider and the time, in one bordered row. The explain skill now says to take controls from an established kit and to ask before inventing one.
- On the replay page each worker is a numbered chip with a shell icon, and every quilt or git call is a chip followed by what it acted on and how it ended.
- The quilt mark is three branches drawn as threads that twist together and part again, in its own pink, purple and cyan. Chips on the replay page have no fill.
- The palette takes its hues from an early adventure game: cyan, yellow, blue, magenta, green and red over a deep violet night. Checked for colour-vision separation in both modes in the order the charts place them. Every picture and the page are redrawn from it.
- The replay page calls the workers Agent 1 to Agent 4 and the plan branch "the plan", and says in a few words what each agent was asked. Branch names stay in tooltips.
- Flame graphs are coloured by depth, from violet embers at the base to yellow at the tips, with one ramp in `scripts/tokens.py`.
- Each column of the replay page has a two-line header: its name with the repository on the right, then the screen being shown (who, orchestrator or subagent, and its branch) with the others as small chips on the right.
- The replay player marks each key moment with a dash on the timeline, says in one sentence what it shows on a row beneath, and pauses there for a few seconds while playing. Selecting a dash jumps to it.
- What quilt does has its own symbols in the icon set, drawn as Git draws a branch or a merge: plan, assign, join, tested, retry. On the replay page a quilt step is a chip with one short word and the mark's three colours as a stripe on its left edge. An agent going again is a retry, shown as ordinary work and not as an error.
- The replay page's summary is a Benchmarks section: a plain table of time, conflicts and tests, with a play button on each row. Each scenario card reads as the request a person would make.
- A reader who scrolls a transcript keeps their place while the replay plays; a bar under the transcript returns to following it.
- Each scenario card on the replay page lists exactly what each of the four agents was asked, numbered to match Agent 1 to Agent 4, and an agent's line starts from the same words.
- On the replay page the plan step shows the file with each hole labelled for its agent, in place of a row per assignment, and the symbols in chips are larger.
- While the replay plays, a key moment that belongs to one agent turns that column to the agent's own screen with its turn open, then back to main. The caption is its own row under a rule, with an info icon and chips for the side and the agent.
