# Layers

Every part of quilt, as five layers stacked from the ground up. Each layer uses only the ones beneath it, so the pages can be read in order, simplest first.

<div class="stack" role="img" aria-label="quilt's five layers, top to bottom. Surfaces: the commands, status, survey, brief and the tool server. Coordination: patches, plans, locks, assignments and pins. Merging: the merge, the check, kinds of file. Workspace: branches, views, saving and private ports. Ground: Git, units, errors and output.">
<a class="layer" style="--tone:var(--edit)" href="#/layers/surfaces"><b>5 · Surfaces</b><span>How a person or an agent talks to quilt</span><i><code>run</code><code>status</code><code>survey</code><code>brief</code><code>mcp</code></i></a>
<a class="layer" style="--tone:var(--stitch)" href="#/layers/coordination"><b>4 · Coordination</b><span>Who changes what, agreed before work starts</span><i><code>quilt:patch</code><code>plan</code><code>assign</code><code>lock</code><code>pin</code></i></a>
<a class="layer" style="--tone:var(--merge)" href="#/layers/merging"><b>3 · Merging</b><span>What reaches the main line, and when</span><i><code>merge</code><code>check</code><code>code</code><code>list</code><code>derived</code><code>opaque</code></i></a>
<a class="layer" style="--tone:var(--quilt)" href="#/layers/workspace"><b>2 · Workspace</b><span>Where one agent works, apart from the others</span><i><code>branch</code><code>overlay</code><code>clone</code><code>copy</code><code>save</code><code>localhost</code></i></a>
<a class="layer" style="--tone:var(--read)" href="#/layers/ground"><b>1 · Ground</b><span>What quilt reads a repository with</span><i><code>git</code><code>tree-sitter</code><code>unit</code><code>error</code></i></a>
</div>

## How to read a layer page

Each layer page has the same parts, in the same order.

| Part | Says |
|---|---|
| Overview | What the layer is for, in one paragraph |
| Philosophy | Which of the [root principles](intro.md#philosophy) it leans on, and the rules it adds |
| Paradigms | The well-known ideas it borrows |
| One section per part | What it is, an example, the source file, the tests, and where the exact rules are |

## The layers at a glance

| Layer | Parts | Source |
|---|---|---|
| [1 · Ground](layers/ground.md) | Git, units, errors, output | `git.rs`, `units.rs`, `error.rs`, `out.rs` |
| [2 · Workspace](layers/workspace.md) | Branches, views, saving, private ports | `task.rs`, `view.rs`, `ports.rs`, `alone.rs` |
| [3 · Merging](layers/merging.md) | The merge, the check, kinds of file | `merge.rs` |
| [4 · Coordination](layers/coordination.md) | Patches, plans, locks and assignments, pins | `patches.rs`, `plan.rs`, `locks.rs`, `pin.rs` |
| [5 · Surfaces](layers/surfaces.md) | Commands, status, survey, brief and init, tool server | `main.rs`, `status.rs`, `survey.rs`, `mcp.rs` |

The source files are under [`src/`](https://github.com/drksci/quilt/tree/main/src) and the tests under [`tests/conformance/`](https://github.com/drksci/quilt/tree/main/tests/conformance). The tests run `git quilt` as a command, so what they check is what a user sees.
