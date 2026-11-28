---
home: true
title: Many agents, one repository
---
<div class="hero">
<img src="pages/logo.svg" alt="">
<h1>Many agents, one repository.</h1>
<p>Git subcommands for running coding agents side by side, without a worktree each.</p>
<p class="paste">Paste this to your agent. Nothing to install.</p>
<pre><code>Use quilt for this repository: https://drksci.github.io/quilt/llms.txt</code></pre>
<div class="actions">
<a class="button primary" href="usage">Get started</a>
<a class="button" href="pages/">Watch a replay</a>
<a class="button" href="https://github.com/drksci/quilt">GitHub</a>
</div>
<picture class="hero-picture"><source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="img/hero-tall-dark.svg"><source media="(max-width: 640px)" srcset="img/hero-tall-light.svg"><source media="(prefers-color-scheme: dark)" srcset="img/hero-dark.svg"><img alt="One request to httpx, given to four agents. quilt lays the change out piece by piece in the one repository, each agent fills its own pieces at the same time, and each merges when done, with nothing installed. With a git worktree each, the repository exists four times and is installed four times." src="img/hero-light.svg"></picture>
</div>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--bad)" aria-hidden="true"><use href="pages/icons.svg#conflict"/></svg>The problem</small>
<h2>Four agents get in each other's way</h2>
<p>The usual fix is a worktree each, and it has costs.</p>
<a href="status#the-first-real-task-with-real-agents-and-the-rerun-with-an-outline">The httpx run</a> · <a href="status#real-agents-both-ways">The flask runs</a>
</div>
<table>
<thead><tr><th>With a worktree each</th><th>Seen in</th></tr></thead>
<tbody>
<tr><td>A copy each: 94 MB for four agents</td><td>httpx</td></tr>
<tr><td>Three of four merges collided</td><td>flask</td></tr>
<tr><td>A signature change broke its callers</td><td><a href="scenarios#5-an-agent-changes-a-signature-that-another-agents-branch-calls">scenario 5</a></td></tr>
</tbody>
</table>
</section>
<section class="idea wide">
<div>
<small><svg class="ic" style="color:var(--quilt)" aria-hidden="true"><use href="pages/icons.svg#plan"/></svg>The idea</small>
<h2>Outline the work, then give each agent a view</h2>
<p>To test code that calls a service nobody has written yet, you mock the service. quilt does the same in the repository: a request is outlined as patches, each agent gets a view and fills one, and each fill merges when it is done. A change to a signature has its checks run first.</p>
<a href="design#the-seven-steps">Each step, with its picture</a>
</div>
<picture class="flow"><source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="img/flow-tall-dark.svg"><source media="(max-width: 640px)" srcset="img/flow-tall-light.svg"><source media="(prefers-color-scheme: dark)" srcset="img/flow-dark.svg"><img alt="The request flows in seven steps: a request arrives; outline the shared patches; branch out, a view each; each agent fills its patch; merge each fill, no checks; only if a signature changes, checks run and callers update; the plan merges as one change." src="img/flow-light.svg"></picture>
</section>
<section class="idea">
<div>
<small><svg class="ic" style="color:var(--stitch)" aria-hidden="true"><use href="pages/icons.svg#hole"/></svg>2 · A patch</small>
<h2>Any change, in pieces</h2>
<p>Each patch is one piece of the change, given to one agent: a function, a config section, a page of docs, a whole file. A comment marks it, in any language (<a href="https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_patches.py">evidence</a>).</p>
<a href="design#a-patch-a-marked-working-stand-in">How patches work</a>
</div>
<picture><source media="(prefers-color-scheme: dark)" srcset="img/patches-dark.svg"><img alt="A file as four patches: each a function signature, a quilt:patch comment naming its agent, and a stand-in body." src="img/patches-light.svg"></picture>
</section>
<section class="idea">
<div>
<small><svg class="ic" style="color:var(--quilt)" aria-hidden="true"><use href="pages/icons.svg#branch"/></svg>3 · A view</small>
<h2>No copy per agent</h2>
<p>Each agent gets a thin layer over the one repository. The installed dependencies are already there (<a href="https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py">evidence</a>).</p>
<a href="design#a-view-the-repository-privately">How views work</a>
</div>
<picture><source media="(prefers-color-scheme: dark)" srcset="img/topology-dark.svg"><img alt="quilt keeps one repository and gives each of four agents a thin layer that holds only what that agent changed. git worktree gives each agent a full copy of the repository." src="img/topology-light.svg"></picture>
</section>
<section class="idea">
<div>
<small><svg class="ic" style="color:var(--merge)" aria-hidden="true"><use href="pages/icons.svg#join"/></svg>4 to 7 · The merge rule</small>
<h2>Finished work merges at once</h2>
<p>A change nothing else depends on merges with no checks (<a href="https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py">evidence</a>). A change to something others use, such as a signature, has the checks run first.</p>
<a href="design#the-merge-rule-a-body-at-once-a-signature-checked">How merging works</a>
</div>
<picture><source media="(prefers-color-scheme: dark)" srcset="img/bodies-dark.svg"><img alt="A branch that only fills a body merges into the main line at once. A branch that changes a signature has the checks run first." src="img/bodies-light.svg"></picture>
</section>
<section class="idea">
<div>
<small><svg class="ic" style="color:var(--quilt)" aria-hidden="true"><use href="pages/icons.svg#quilt"/></svg>You will not notice it</small>
<h2>Nothing added, nothing left behind</h2>
<a href="design#where-the-model-comes-from">Why it can stay out of the way</a>
</div>
<ul class="plain">
<li><b>Nothing is added to the repository.</b> State stays inside <code>.git</code>.</li>
<li><b>Agents use Git as they always do.</b> Each branch is an ordinary branch, each merge an ordinary merge commit (<a href="https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py">evidence</a>).</li>
<li><b>Your checkout is left alone</b> until a branch merges into it (<a href="https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py">evidence</a>).</li>
<li><b>Work is not lost.</b> What a command wrote is committed to its branch (<a href="https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py">evidence</a>).</li>
<li><b>It cleans up after itself.</b> The main line never carries a stand-in (<a href="https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_patches.py">evidence</a>).</li>
<li><b>It tells the agent what to do next.</b> Every refusal names the command (<a href="https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py">evidence</a>).</li>
</ul>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--bad)" aria-hidden="true"><use href="pages/icons.svg#conflict"/></svg>Side by side</small>
<h2>Four agents, one file</h2>
<p>A worktree each means four versions of the same changelog, and three merges that conflict. Here the file is laid out once and each agent fills its own patch. If one agent changes a function another calls, quilt runs the checks first and tells the caller to update.</p>
<a href="design#compared-with-a-git-worktree-per-agent">Compared with a worktree</a> · <a href="scenarios">Every case, with real output</a>
</div>
<picture><source media="(prefers-color-scheme: dark)" srcset="img/conflict-dark.svg"><img alt="Four agents add to one file and one changelog. With a worktree each, three of four merges conflict in the changelog and are settled by hand. With quilt the file is four patches, each agent fills its own, and no merge conflicts." src="img/conflict-light.svg"></picture>
</section>
<section class="idea">
<div>
<small><svg class="ic" style="color:var(--merge)" aria-hidden="true"><use href="pages/icons.svg#check"/></svg>Benchmark</small>
<h2>Against a worktree per agent</h2>
<p>The same comparison over four whole tasks on flask, four Claude Code agents at once, one run per task.</p>
<a href="benchmarks">Method and results</a>
</div>
<table>
<thead><tr><th>Tool</th><th>Tasks resolved</th><th>Disk added</th><th>Agent cost</th><th>Score</th></tr></thead>
<tbody>
<tr><td><b>quilt</b></td><td><b>4/4</b></td><td><b>1 MB</b></td><td><b>$0.35</b></td><td><b>65</b></td></tr>
<tr><td>git worktree</td><td>3/4</td><td>256 MB</td><td>$0.41</td><td>33</td></tr>
</tbody>
</table>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--soft)" aria-hidden="true"><use href="pages/icons.svg#info"/></svg>Status</small>
<h2>Alpha</h2>
</div>
<p>These results are early. Tested on Linux only. Each task has been run once, and the tasks are small. <a href="status">Status</a> lists what is built and what is not verified.</p>
</section>
