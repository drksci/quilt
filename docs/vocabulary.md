# Vocabulary

Every term these pages use, said first in Git's words. quilt adds as few words as it can: where Git or GitHub already has a word (branch, merge, out of date, check, conflict), quilt uses it.

## The words, by layer

The [layers](layers/README.md) introduce these in order, from the ground up.

### Ground

| Term | Means | In Git's terms | Where |
|---|---|---|---|
| **Main line** | The branch the main checkout is on, which work merges into | `main`, or whatever `HEAD` names | [Ground](layers/ground.md) |
| **Main checkout** | The repository's own working directory, where a person works | The working tree | [Ground](layers/ground.md) |
| **Unit** | A function, method or class: any syntax node with a name and a body | A hunk's enclosing function | [Ground](layers/ground.md#units) |
| **Signature** | The text of a unit before its body: name, parameters, return type | — | [Ground](layers/ground.md#units) |
| **Body** | The inside of a unit, with nested units cut out | — | [Ground](layers/ground.md#units) |
| **Loose text** | Lines in a file that belong to no unit, such as imports | — | [Ground](layers/ground.md#units) |

### Workspace

| Term | Means | In Git's terms | Where |
|---|---|---|---|
| **Branch** | One agent's unit of work. The source calls it a task | A branch nobody has to check out | [Workspace](layers/workspace.md#branches) |
| **View** | The repository as one branch has it, on disk, sharing every file it has not changed | A linked worktree whose files are borrowed, not checked out | [Workspace](layers/workspace.md#views) |
| **Tier** | The kind of view: `overlay`, `clone`, `copy` or `checkout` | — | [Workspace](layers/workspace.md#views) |
| **Save** | The commit quilt makes of whatever a command left in its view when it ends | `git commit -a` on the branch | [Workspace](layers/workspace.md#saving) |
| **Private ports** | A `localhost` of a command's own, so two test runs cannot clash on a port | — | [Workspace](layers/workspace.md#ports) |

### Merging

| Term | Means | In Git's terms | Where |
|---|---|---|---|
| **Merge** | `git quilt merge`: merge a branch onto the current main line, check it if needed, and move the main line | `git merge`, made without touching a checkout | [Merging](layers/merging.md) |
| **Check** | The repository's own test command, run before a merge that changes a signature | A required status check | [Merging](layers/merging.md#the-check) |
| **Out of date** | A branch the main line has moved past in a way that matters to it | GitHub's "This branch is out-of-date" | [Merging](layers/merging.md) |
| **Update** | What an agent does to an out-of-date branch: `git merge main` in its view | GitHub's "Update branch" | [Merging](layers/merging.md) |
| **Kind of file** | `code`, `list`, `derived` or `opaque`, each merged by its own rule | `.gitattributes` merge drivers | [Merging](layers/merging.md#kinds-of-file) |
| **Overlap** | Two branches changing the same unit or file, reported before either merges | A future merge conflict | [Surfaces](layers/surfaces.md#status) |

### Coordination

| Term | Means | In Git's terms | Where |
|---|---|---|---|
| **Patch** | A piece of a change: a unit with its final signature and a working stand-in body, marked by a `quilt:patch` comment. Not a diff file | — | [Coordination](layers/coordination.md#patches) |
| **Stand-in** | The temporary body of a patch, which returns exactly the examples in its doc comment | A mock or stub | [Coordination](layers/coordination.md#patches) |
| **Open / filled** | A patch is open while its marker is in the source, filled once a branch removes it | — | [Coordination](layers/coordination.md#patches) |
| **Outline** | The commit that holds every patch of a plan, before any is filled | — | [Coordination](layers/coordination.md#plans) |
| **Fill** | Replacing a stand-in with the real body and removing its marker; also the branch that does it | — | [Coordination](layers/coordination.md#plans) |
| **Plan** | A TOML file naming the outline, the check, and each fill with its command | — | [Coordination](layers/coordination.md#plans) |
| **Assign** | Give a unit or file to one branch; `git quilt assign` | GitHub's "Assignees" | [Coordination](layers/coordination.md#locks-and-assignments) |
| **Lock** | A person's hold on a unit, file or directory that stops every branch merging a change to it | `git lfs lock` | [Coordination](layers/coordination.md#locks-and-assignments) |
| **Pin** | An assignment made automatically at a branch's first edit to a unit | — | [Coordination](layers/coordination.md#pins) |

### Surfaces

| Term | Means | Where |
|---|---|---|
| **Status** | What each branch in flight changes, and where branches overlap | [Surfaces](layers/surfaces.md#status) |
| **Brief** | A briefing for an agent, built from what the repository already has | [Surfaces](layers/surfaces.md#brief-and-init) |
| **Survey** | A report of how the repository's own history would have collided | [Surfaces](layers/surfaces.md#survey) |
| **Tool server** | `git quilt mcp`: the same commands as Model Context Protocol tools | [Surfaces](layers/surfaces.md#tool-server) |

## Words quilt does not use

The source and older pages may still show these. Each has a plain word in its place.

| Not used | Say instead |
|---|---|
| task | branch |
| transaction, snapshot | branch, view |
| hole | open patch |
| split, claim, land | plan, assign, merge |
