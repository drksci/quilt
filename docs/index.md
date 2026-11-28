---
home: true
title: Many agents, one repository
---
<div class="hero">
<img src="pages/logo.svg" alt="">
<h1>Many agents, one repository.</h1>
<p>Git subcommands for running coding agents side by side, without a worktree each.</p>
<pre><code>uv tool install git+https://github.com/drksci/quilt</code></pre>
<div class="actions">
<a class="button primary" href="usage">Get started</a>
<a class="button" href="pages/">Watch a replay</a>
<a class="button" href="https://github.com/drksci/quilt">GitHub</a>
</div>
</div>

<section class="idea wide" id="flow">
<div>
<h2>How it flows</h2>
<p>A request is outlined as patches, each agent gets a view and fills one, and each fill merges when it is done. A change to a signature has its checks run first.</p>
<a href="design#the-parts-together">Each step, with its picture</a>
</div>
<picture class="flow"><source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="img/flow-tall-dark.svg"><source media="(max-width: 640px)" srcset="img/flow-tall-light.svg"><source media="(prefers-color-scheme: dark)" srcset="img/flow-dark.svg"><img alt="The request flows in seven steps: a request arrives; outline the shared patches; branch out, a view each; each agent fills its patch; merge each fill, no checks; only if a signature changes, checks run and callers update; the plan merges as one change." src="img/flow-light.svg"></picture>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--quilt)" aria-hidden="true"><use href="pages/icons.svg#branch"/></svg>1 · A view</small>
<h2>No copy per agent</h2>
<p>Each agent gets a thin layer over the one repository. The installed dependencies are already there.</p>
<a href="design#a-view-the-repository-privately">How views work</a>
</div>
<picture><source media="(prefers-color-scheme: dark)" srcset="img/topology-dark.svg"><img alt="quilt keeps one repository and gives each of four agents a thin layer that holds only what that agent changed. git worktree gives each agent a full copy of the repository." src="img/topology-light.svg"></picture>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--stitch)" aria-hidden="true"><use href="pages/icons.svg#hole"/></svg>2 · A patch</small>
<h2>Any change, in pieces</h2>
<p>A change is laid out as patches. Each is one piece, given to one agent: a function, a config section, a page of docs, a whole file. A comment marks it, in any language.</p>
<a href="design#a-patch-a-marked-working-stand-in">How patches work</a>
</div>
<picture><source media="(prefers-color-scheme: dark)" srcset="img/patches-dark.svg"><img alt="A file as four patches: each a function signature, a quilt:patch comment naming its agent, and a stand-in body." src="img/patches-light.svg"></picture>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--merge)" aria-hidden="true"><use href="pages/icons.svg#join"/></svg>3 · The merge rule</small>
<h2>Finished work merges at once</h2>
<p>A change nothing else depends on merges with no checks. A change to something others use, such as a signature, has the checks run first.</p>
<a href="design#the-merge-rule-a-body-at-once-a-signature-checked">How merging works</a>
</div>
<picture><source media="(prefers-color-scheme: dark)" srcset="img/bodies-dark.svg"><img alt="A branch that only fills a body merges into the main line at once. A branch that changes a signature has the checks run first." src="img/bodies-light.svg"></picture>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--bad)" aria-hidden="true"><use href="pages/icons.svg#conflict"/></svg>Without the conflicts</small>
<h2>Four agents, one file</h2>
<p>A worktree each means four versions of the same changelog, and three merges that conflict. Here the file is laid out once and each agent fills its own patch.</p>
<a href="design#compared-with-a-git-worktree-per-agent">Compared with a worktree</a>
</div>
<picture><source media="(prefers-color-scheme: dark)" srcset="img/conflict-dark.svg"><img alt="Four agents add to one file and one changelog. With a worktree each, three of four merges conflict in the changelog and are settled by hand. With quilt the file is four patches, each agent fills its own, and no merge conflicts." src="img/conflict-light.svg"></picture>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--quilt)" aria-hidden="true"><use href="pages/icons.svg#plan"/></svg>Together</small>
<h2>Four agents, one request</h2>
<p>The plan assigns a patch to each agent. They work at the same time, and each merges when it is done.</p>
<a href="pages/">Watch it run</a>
</div>
<picture><source media="(prefers-color-scheme: dark)" srcset="img/views-dark.svg"><img alt="Four agents work at the same time, each in its own thin layer, and each merges into the main line as soon as it finishes." src="img/views-light.svg"></picture>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--merge)" aria-hidden="true"><use href="pages/icons.svg#check"/></svg>Benchmark</small>
<h2>Against a worktree per agent</h2>
<p>Four tasks on flask, four Claude Code agents at once, one run per task.</p>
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
<p>Tested on Linux only. Each task has been run once, and the tasks are small. <a href="status">Status</a> lists what is built and what is not verified.</p>
</section>
