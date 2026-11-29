<div class="trail"><a href="#/">quilt</a><span><a href="#/layers/README">Layers</a></span><span>4 · Coordination</span></div>

# Coordination

Who changes what, agreed before work starts. A patch puts the shared piece of a change in first, as a working stand-in. A plan runs a whole change as patches and fills. Locks, assignments and pins say which branch may change a unit. Built on [Merging](layers/merging.md).

<picture><source media="(prefers-color-scheme: dark)" srcset="img/patches-dark.svg"><img alt="A file as four patches. Each is a function signature, a quilt:patch comment naming the branch that will fill it, and a stand-in body." src="img/patches-light.svg" width="100%"></picture>

## Philosophy

From the [root](intro.md#philosophy):

- **Judgement where it is a matter of judgement.** How to split a request, and what a stand-in should return, are the person's or the agent's call. quilt takes the result.
- **Derive, do not hand-write.** A patch is marked by plain text in a comment, so it works in any language with no code per language.
- **Leave nothing behind.** Locks and assignments are refs under `refs/quilt/`; there is no server.

Added here:

- **A patch is tracked by its marker, not its name.** Rename it, move it to another file or change its signature, and it is still found and still assigned.
- **A lock is reported, not enforced at the edit.** It stops a merge, never a write.

## Paradigms

- **Contracts first, as with a mock in a test.** Agree the shape, fake the body, build against it.
- **Compare-and-swap on refs.** Git creates a ref only if it does not exist, so the ref is the lock.

## Patches

A **patch** is a unit with its final signature and a working stand-in body, marked by a `quilt:patch ID` comment. `quilt:patch ID for BRANCH` also names the branch that will fill it. It is open while the marker is there and filled once a branch removes it.

```python
def slugify(text):
    """Lower-case text, with its words joined by hyphens.

    slugify("Hello World")  ->  "hello-world"
    slugify("  a  b ")      ->  "a-b"
    """
    # quilt:patch slugify for fill-slugify
    if text == "Hello World":
        return "hello-world"
    if text == "  a  b ":
        return "a-b"
    raise NotImplementedError("slugify: only the examples above work until this patch is filled")
```

The stand-in returns exactly the examples in the doc comment, so code that calls it builds and its tests run before it is written. Markers are found with `git grep`, so any branch can be read without a checkout.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/tracked-dark.svg"><img alt="One patch before and after its function is renamed and moved to another file. The quilt:patch comment moves with it, so it is still tracked and still assigned." src="img/tracked-light.svg" width="100%"></picture>

| | |
|---|---|
| Source | [`src/patches.rs`](https://github.com/drksci/quilt/blob/main/src/patches.rs) |
| Tests | [`test_cli_patches.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_patches.py) |
| Detail | [Rules: patches](rules.md#patches) |

## Plans

A **plan** is a small TOML file that runs a whole change as a fixed procedure: check the outline, assign each patch, run every fill at once in its own view, merge each fill as it finishes, then merge the plan's branch into the main line.

```toml
name = "helpers"                         # the plan's branch
check = "pytest -q"                      # used where a merge needs a check

[[fill]]
branch = "fill-slugify"
patches = ["helpers.slugify"]            # marked `quilt:patch helpers.slugify` in the stand-in
prompt_file = "prompts/slugify.md"       # optional, relative to this file
run = "claude -p \"$QUILT_PROMPT\""
```

A fill that changes a signature changes the plan: once it has merged, any fill that uses what it changed is brought up to date and run again with a note in `QUILT_NOTE`. Each step is written to a log as one line of JSON.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/done-dark.svg"><img alt="With no patch open, the plan branch merges into the main line as one change. The four functions are filled, and no quilt:patch comment or stand-in reaches the main line." src="img/done-light.svg" width="100%"></picture>

| | |
|---|---|
| Source | [`src/plan.rs`](https://github.com/drksci/quilt/blob/main/src/plan.rs) |
| Tests | [`test_cli_plan.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_plan.py) |
| Use case | [Helper](examples/helper.md) |
| Detail | [Rules: a plan is a procedure](rules.md#a-plan-is-a-procedure), [Usage: plan a change](usage.md#plan-a-change) |

## Locks and assignments

A **lock** is a person's hold on a unit, a file or a directory. It keeps every branch from merging a change to it, which is how a specification or a test is kept from being edited to fit the code. An **assignment** gives a unit to the branch that will fill it, and may name a unit that does not exist yet. `git quilt assign` is the same command as `git quilt lock`.

Both are refs under `refs/quilt/locks/`. A branch's lock lapses after eight hours idle (`QUILT_LOCK_IDLE`), so a crashed agent does not hold a unit forever. A person's lock does not lapse.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/locks-dark.svg"><img alt="Real output: a lock on tests/ is listed, and a merge of a branch that changes it is refused with the next step." src="img/locks-light.svg" width="100%"></picture>

| | |
|---|---|
| Source | [`src/locks.rs`](https://github.com/drksci/quilt/blob/main/src/locks.rs) |
| Tests | [`test_cli_locks.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_locks.py) |
| Detail | [Rules: locks and assignments](rules.md#locks-and-assignments) |

## Pins

A **pin** is an assignment made from the edit itself. `git quilt pin FILE...`, run in a view after an edit, assigns to the branch each function those files have just changed. A second branch that starts on the same function hears of it at its first edit, not at its merge. `git quilt hook` does the same from an agent's tool hook. Not yet run under a real agent.

| | |
|---|---|
| Source | [`src/pin.rs`](https://github.com/drksci/quilt/blob/main/src/pin.rs) |
| Tests | [`test_cli_pin.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_pin.py) |
| Detail | [Usage: pin what a branch starts changing](usage.md#pin-what-a-branch-starts-changing) |

<div class="pending"><b>To be written:</b> the plan file field by field, the plan log's schema, how a plan resumes after it stops part-way, and patches that are not functions (a class, a config block, a page of docs).</div>
