# Use cases

Four real runs, each told from the scene to the result: what the project was, what was asked, what happened with a git worktree each and with quilt, and what the run does not show. Every figure and every line of output comes from a recorded run.

<div class="card-grid">
<a href="#/examples/helper" style="--tone:var(--stitch)"><span class="tag">WordPress · four agents</span><b><svg class="ic" style="color:var(--stitch)" aria-hidden="true"><use href="pages/icons.svg#hole"/></svg>Helper</b><span>One shared function goes in first as a stand-in; four agents fill it and its six callers at once. 207 of 207 tests both ways, 414 MB against 1 MB.</span></a>
<a href="#/examples/changelog" style="--tone:var(--merge)"><span class="tag">Shared files</span><b><svg class="ic" style="color:var(--merge)" aria-hidden="true"><use href="pages/icons.svg#join"/></svg>Changelog</b><span>Three agents each add a line to the end of one file. Every merge after the first conflicts in Git; quilt keeps every line.</span></a>
<a href="#/examples/signature" style="--tone:var(--bad)"><span class="tag">Signatures</span><b><svg class="ic" style="color:var(--bad)" aria-hidden="true"><use href="pages/icons.svg#conflict"/></svg>Signature</b><span>A function's signature changes under another agent's new code. Git merges both and the main line fails; quilt checks first and says how to fix it.</span></a>
<a href="#/examples/ports" style="--tone:var(--thread)"><span class="tag">Environment</span><b><svg class="ic" style="color:var(--thread)" aria-hidden="true"><use href="pages/icons.svg#check"/></svg>Ports</b><span>Two test runs start a server on the same port at the same moment. One fails with a worktree each; with quilt each has a localhost of its own.</span></a>
</div>

More cases, each in a few lines with its real output, are on [Scenarios](scenarios.md). The figures for all seven WordPress changes are on [Benchmarks](benchmarks.md).
