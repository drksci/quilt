<div class="hero">
<img src="pages/logo.svg" alt="">
<h1>Many agents, one repository.</h1>
<p>Git subcommands for running coding agents side by side, without a worktree each.</p>
<p class="paste">Paste this to your agent. It fetches quilt itself.</p>
<pre><code>Use quilt for this repository: https://drksci.github.io/quilt/llms.txt</code></pre>
<div class="actions">
<a class="button primary" href="#/usage">Get started</a>
<a class="button" href="pages/index.html" target="_self">Watch a replay</a>
<a class="button" href="https://github.com/drksci/quilt">GitHub</a>
</div>
<picture class="hero-picture"><source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="img/hero-tall-dark.svg"><source media="(max-width: 640px)" srcset="img/hero-tall-light.svg"><source media="(prefers-color-scheme: dark)" srcset="img/hero-dark.svg"><img alt="One request to WordPress, split across four agents, on one console screen. Each agent works in a view of its own over the one repository. The change is laid out as patches, each agent fills its own, and each merges when done. Then the same request run both ways, with no model: 207 of 207 withheld tests pass with both, a git worktree each adds 414 MB and four set-ups, quilt adds 1 MB." src="img/hero-light.svg"></picture>
</div>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--bad)" aria-hidden="true"><use href="pages/icons.svg#conflict"/></svg>Why</small>
<h2>A worktree each has a price</h2>
<p>Four agents on one checkout overwrite each other. A worktree each keeps them apart, and costs something at every step.</p>
</div>
<table>
<thead><tr><th>With a worktree each</th><th>Seen</th></tr></thead>
<tbody>
<tr><td>A full copy each, set up again</td><td>341 to 583 MB for four agents on WordPress, against 1 MB (<a href="#/status?id=wordpress-seven-real-changes-both-ways">runs</a>)</td></tr>
<tr><td>Every agent adds a changelog line, and they collide</td><td>A conflict in each file (<a href="#/scenarios?id=7a-every-agent-adds-a-changelog-line-two-add-a-dependency-line">scenario 7a</a>)</td></tr>
<tr><td>A signature change merges cleanly and breaks its callers</td><td>Both merge, and the main line fails (<a href="#/scenarios?id=5-an-agent-changes-a-signature-that-another-agents-branch-calls">scenario 5</a>)</td></tr>
</tbody>
</table>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--quilt)" aria-hidden="true"><use href="pages/icons.svg#branch"/></svg>1 · Views</small>
<h2>One repository, a view each</h2>
<p>An agent works in a thin layer over the one repository. The layer holds only what that agent changed, and the installed dependencies are already there.</p>
<p class="more"><a href="#/design?id=a-view-the-repository-privately">How views work</a> · <a href="https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py">tests</a></p>
</div>
<table>
<thead><tr><th>Four agents on WordPress (<a href="#/status?id=wordpress-seven-real-changes-both-ways">run</a>)</th><th>A worktree each</th><th>A view each</th></tr></thead>
<tbody>
<tr><td>Copies of the repository</td><td>4</td><td>1</td></tr>
<tr><td>Set-ups</td><td>4, of 1.8 to 2.0 s each</td><td>none</td></tr>
<tr><td>Disk added</td><td>414 MB</td><td>1 MB</td></tr>
</tbody>
</table>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--stitch)" aria-hidden="true"><use href="pages/icons.svg#hole"/></svg>2 · Patches</small>
<h2>The shared piece goes in first, as a stand-in</h2>
<p>As with a mock in a test: agree the shape, fake the body, build against it. The shared piece goes in with its final signature and a stand-in body, marked by a <code>quilt:patch</code> comment. That is a patch. It can be a function, a class, a whole file or a config block.</p>
<p class="more"><a href="#/design?id=a-patch-a-marked-working-stand-in">How patches work</a> · <a href="https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_patches.py">tests</a></p>
</div>
<pre data-lang="php"><code>// src/wp-includes/script-loader.php, in the outline
function wp_remove_surrounding_empty_script_tags( $contents ) {
	// quilt:patch script.strip
	return $contents; // a stand-in, so its six callers already run
}
</code></pre>
</section>

<section class="idea wide">
<div>
<small><svg class="ic" style="color:var(--merge)" aria-hidden="true"><use href="pages/icons.svg#join"/></svg>3 · Merging</small>
<h2>Work merges as it finishes</h2>
<p>Filling in a stand-in cannot break anyone, so it merges at once. Changing a signature can, so the checks run first and the callers are told to update. The main line never carries a stand-in.</p>
<p class="more"><a href="#/design?id=the-merge-rule-a-body-at-once-a-signature-checked">How merging works</a> · <a href="#/scenarios?id=5-an-agent-changes-a-signature-that-another-agents-branch-calls">the refusal, as run</a> · <a href="https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py">tests</a></p>
</div>
<picture><source media="(prefers-color-scheme: dark)" srcset="img/bodies-dark.svg"><img alt="A branch that only fills a body merges into the main line at once, with no checks, because no signature changed." src="img/bodies-light.svg" width="100%"></picture>
</section>

<section class="idea wide">
<div>
<small><svg class="ic" style="color:var(--thread)" aria-hidden="true"><use href="pages/icons.svg#check"/></svg>4 · Ports</small>
<h2>Test runs do not fight over a port</h2>
<p><code>git quilt alone -- vendor/bin/phpunit</code> runs a command with a localhost of its own, and every check quilt runs is run that way. Covered by the <a href="https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_alone.py">tests</a>; not yet timed on WordPress or seen in a run with agents.</p>
<p class="more"><a href="#/usage?id=private-ports-in-a-view">Private ports</a></p>
</div>
<picture><source media="(prefers-color-scheme: dark)" srcset="img/ports-dark.svg"><img alt="With a worktree each, two agents share one port and the second run waits or fails. With quilt each command has a localhost of its own." src="img/ports-light.svg" width="100%"></picture>
</section>

<section class="idea wide">
<div>
<small><svg class="ic" style="color:var(--quilt)" aria-hidden="true"><use href="pages/icons.svg#quilt"/></svg>5 · Footprint</small>
<h2>Nothing added to the repository</h2>
<p>quilt keeps its state inside <code>.git</code>. Its branches and merges are ordinary Git.</p>
</div>
<picture><source media="(prefers-color-scheme: dark)" srcset="img/quiet-dark.svg"><img alt="quilt adds no file, hook or service to the repository. Its state is in refs/quilt and .git/quilt inside .git. Its branches and merges are ordinary Git." src="img/quiet-light.svg" width="100%"></picture>
<ul class="plain">
<li><b>No config file, hook or background service.</b></li>
<li><b>Agents use Git as usual:</b> ordinary branches and merge commits.</li>
<li><b>The main checkout is left alone</b> while agents work.</li>
<li><b>Work is not lost:</b> what a command wrote is committed when it ends.</li>
<li><b>Views are cleaned up:</b> a merged branch's view is removed.</li>
<li><b>Every refusal names the command</b> that fixes it.</li>
</ul>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--bad)" aria-hidden="true"><use href="pages/icons.svg#conflict"/></svg>Scenarios</small>
<h2>Twenty-five cases, run both ways</h2>
<p>quilt handles 13 and flags 9 early. Two behave as in Git and one is not handled. Each case shows the real output.</p>
<p class="more"><a href="#/scenarios">All scenarios</a></p>
</div>
<table>
<thead><tr><th>When</th><th>git worktree</th><th>quilt</th></tr></thead>
<tbody>
<tr><td>An agent needs code another is still writing</td><td>It waits, or guesses the shape</td><td>The stand-in is already there</td></tr>
<tr><td>Two agents fill the same piece</td><td>Conflict at the second merge</td><td>Shown by <code>status</code> while they work</td></tr>
<tr><td>Every agent adds a changelog line</td><td>Conflict at merge</td><td>Every line kept</td></tr>
<tr><td>A signature changes under a caller</td><td>Main line breaks</td><td>Checks run first, caller is told</td></tr>
<tr><td>An agent leaves the stand-in</td><td>It merges and ships</td><td>Merge refused until it is filled</td></tr>
</tbody>
</table>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--merge)" aria-hidden="true"><use href="pages/icons.svg#check"/></svg>Results</small>
<h2>Seven WordPress changes, both tools</h2>
<p>Seven real changes from WordPress's history, three of them security fixes, each split four ways. The change's own diff stands in for the agents, so no model is involved and the figures measure the tools alone.</p>
<p>No run with real agents on WordPress has been counted yet, so nothing here compares agent cost or time.</p>
<p class="more"><a href="#/status?id=wordpress-seven-real-changes-both-ways">Every row</a> · <a href="#/benchmarks">Method</a></p>
</div>
<table>
<thead><tr><th>Across the seven</th><th>git worktree</th><th>quilt</th></tr></thead>
<tbody>
<tr><td>Withheld tests passing</td><td>all, in all seven</td><td>all, in all seven</td></tr>
<tr><td>Merges refused</td><td>0</td><td>0</td></tr>
<tr><td>Disk added</td><td>341 to 583 MB</td><td>1 MB</td></tr>
<tr><td>Wall time</td><td>4.0 to 6.6 s</td><td>2.2 to 5.4 s</td></tr>
</tbody>
</table>
</section>

<section class="idea">
<div>
<small><svg class="ic" style="color:var(--soft)" aria-hidden="true"><use href="pages/icons.svg#info"/></svg>Status</small>
<h2>Alpha</h2>
</div>
<div>
<p>quilt is one Rust binary. Its tests pass on Linux and macOS in CI, and the overlay view is Linux only. Nobody has used it on a Mac yet.</p>
<p class="more"><a href="#/status">What is built, measured and not verified</a></p>
</div>
</section>
