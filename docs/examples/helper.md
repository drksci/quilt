# Helper

One careful helper for WordPress, written by four agents at once: one writes the helper, three rewrite the six places that need it. Run both ways, with a git worktree each and with quilt.

<picture>
<source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="img/hero-tall-dark.svg">
<source media="(max-width: 640px)" srcset="img/hero-tall-light.svg">
<source media="(prefers-color-scheme: dark)" srcset="img/hero-dark.svg">
<img alt="One request to WordPress, split across four agents, on one console screen. Each agent works in a view of its own over the one repository. The change is laid out as patches, each agent fills its own, and each merges when done. Then the same request run both ways, with no model: 207 of 207 withheld tests pass with both, a git worktree each adds 414 MB and four set-ups, quilt adds 1 MB." src="img/hero-light.svg" width="100%">
</picture>

*The recording is drawn from the logged run. With motion turned off it shows the final frame.*

## The scene

WordPress captures inline JavaScript in several places, and each of them strips the surrounding `<script>` tags with its own hand-written regular expression. The project replaced all of them with one function, `wp_remove_surrounding_empty_script_tags()`, which does it properly and complains when it is misused ([the commit](https://github.com/WordPress/wordpress-develop/commit/8c0adc93)).

That is a good test of several agents at once. The change has one shared piece, the helper, and six callers spread over different files: the Customizer manager, the archives and categories widgets, `functions.php`, `theme.php` and others. Every caller depends on the helper's signature, and none depends on its body.

## The request

> we strip script tags off captured javascript with a regex in six places and hope. write one careful helper, wp_remove_surrounding_empty_script_tags(), that does it properly and complains when it is misused, and use it everywhere

## The experiment

The request is split into four parts, and each part is given to its own agent. No model takes part: each "agent" is a script that applies its share of the real commit's diff. That keeps the agents identical in both runs, so the figures measure the tools alone. The tests that came with the commit are withheld from the agents and run at the end.

| | A worktree each | quilt |
|---|---|---|
| Where each agent works | A `git worktree add`, with the dependencies installed again | A view over the one repository |
| How the helper is shared | Each caller is written without it, and the pieces meet at merge | It goes in first as a patch with a working stand-in |
| How work merges | `git merge` four times | `git quilt plan`: each fill merges as it finishes |

## With quilt, step by step

**1. The outline.** The plan's branch gets the helper with its final signature and a stand-in body that returns its input unchanged. Every file that calls it now loads.

```php
function wp_remove_surrounding_empty_script_tags( $contents ) {
	// quilt:patch script.strip
	return $contents; // a stand-in, so everything that calls this already runs
}
```

**2. Four views.** `git quilt plan` starts four agents at once, each on its own branch in its own view. Nothing is installed again.

**3. The fills.** One agent writes the real body and deletes the marker. The other three change the callers, writing against the signature that is already there.

**4. The merges.** The four branches change different files and no signature changes, so each merges into the plan's branch as soon as it is done, with no check. When no patch is open, the plan's branch merges into the main line once.

## What happened

| | A worktree each | quilt |
|---|---|---|
| Withheld tests passing | 207 of 207 | 207 of 207 |
| Merges refused | 0 | 0 |
| Dependencies installed | 4 times | never |
| Disk added | 414 MB | 1 MB |
| Wall time | 4.0 s | 2.8 s |

Both tools reached the same, correct result. The difference is what it cost: four copies of the repository and four set-ups, against one repository and four thin layers. The time saved is mostly that set-up; with real agents, the agents' own time would dominate, and no run with real agents on WordPress has been counted yet.

Source: [Status: WordPress, seven real changes, both ways](status.md#wordpress-seven-real-changes-both-ways). The six other WordPress changes are in the same table.

## Try it

The same shape on your own repository: put the shared function in first with a stand-in and a marker, then run the fills.

```bash
git quilt plan plans/helpers.toml
```

[Usage: plan a change](usage.md#plan-a-change) has the plan file and its output.
