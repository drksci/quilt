<div class="trail"><a href="#/">quilt</a><span><a href="#/layers/README">Layers</a></span><span>1 · Ground</span></div>

# Ground

What quilt reads a repository with: Git itself, a parser that finds the functions in any file, one error type and one place that prints. Every layer above asks these four parts and nothing else about the repository.

## Philosophy

From the [root](intro.md#philosophy):

- **Derive, do not hand-write.** There is no per-language code. A function is found by one rule applied to any tree-sitter grammar.
- **A coarse fallback that is correct.** A file quilt cannot parse is one unit, which is always safe and only less fine.
- **Every refusal says what to do next.**

Added here:

- **Git is the database.** quilt keeps no store of its own. Everything it knows is read from Git when it is needed, through the `git` command.

## Paradigms

- **A uniform syntax tree.** tree-sitter gives every language the same kind of tree, with fields named `name` and `body` in most grammars. One rule over those two fields replaces a parser per language.
- **Git plumbing.** Reads go through `git` commands such as `git grep`, `git cat-file` and `git merge-tree`, which work on any commit without a checkout.

## Git

quilt runs the `git` binary for everything about the repository: reading trees and commits, searching text, making merges and moving refs. It does not link a Git library, so it behaves exactly as the user's own Git does, with their config.

| | |
|---|---|
| Source | [`src/git.rs`](https://github.com/drksci/quilt/blob/main/src/git.rs) |
| Detail | [Rules: a branch is the unit of work](rules.md#a-branch-is-the-unit-of-work) |

## Units

A **unit** is a function, method or class: any syntax node that has both a name and a body. The text before the body is its **signature**; the body, with nested units cut out, is its **body**. Lines that belong to no unit, such as imports, are the file's **loose text**, read as a list of lines. A unit is addressed as `path::Outer.inner`.

```console
$ git quilt units src/stock.py
src/stock.py (python): 3 units
  Stock       class_definition     lines 3-5, body from line 4
  Stock.take  function_definition  lines 4-5, body from line 5
  allocate    function_definition  lines 7-8, body from line 8
```

<picture><source media="(prefers-color-scheme: dark)" srcset="img/units-dark.svg"><img alt="Real output of git quilt units on a PHP file: each function quilt finds, with its lines." src="img/units-light.svg" width="100%"></picture>

A language with no grammar, or one that cannot load, gives no units, and the file is one unit, `<file>`, spanning every line. That is the coarse fallback: two changes to the file are then treated as one collision, which is always safe.

The split between signature and body is what the [merge rule](layers/merging.md) rests on: a change to a body cannot break code elsewhere, and a change to a signature can.

| | |
|---|---|
| Source | [`src/units.rs`](https://github.com/drksci/quilt/blob/main/src/units.rs) |
| Tests | [`test_cli_units.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_units.py) |
| Detail | [Rules: kinds of file](rules.md#kinds-of-file), [Usage: see what quilt finds in a file](usage.md#see-what-quilt-finds-in-a-file) |

## Errors

There is one error type. Its message is printed as `git quilt: MESSAGE` and says what happened and the exact command that fixes it:

```console
$ git quilt merge agent-b
git quilt: 'agent-b' merges cleanly, and the check `./check` then fails, so nothing was merged.
TypeError: get() takes 1 positional argument but 2 were given
Fix it on the branch: bring it up to date with `git quilt run agent-b -- git merge main`, run the check there, and merge again.
```

| | |
|---|---|
| Source | [`src/error.rs`](https://github.com/drksci/quilt/blob/main/src/error.rs) |
| Recorded in | [Scenario 5](scenarios.md#5-an-agent-changes-a-signature-that-another-agents-branch-calls) |

## Output

Everything quilt prints goes through one module, in two shapes: plain text for a person, and JSON (`--json`) for an agent or a script. Into a pipe, quilt prints only what was asked for, so output stays clean to read as data.

| | |
|---|---|
| Source | [`src/out.rs`](https://github.com/drksci/quilt/blob/main/src/out.rs) |

<div class="pending"><b>To be written:</b> how units are cached between runs, the full list of grammars, and how nested and repeated names are numbered.</div>
