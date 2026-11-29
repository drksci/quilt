// The furniture docsify does not have, added to every page after it is drawn: GitHub's alerts,
// a copy button on each code block, status badges in tables, previous and next links in the
// sidebar's order, and an edit link. Nothing here changes what a page says.
(function () {
  const repo = "https://github.com/drksci/quilt";

  // GitHub's alert syntax, "> [!NOTE]", becomes the same box GitHub draws.
  const alerts = {
    NOTE: ["--edit", "Note"], TIP: ["--merge", "Tip"], IMPORTANT: ["--model", "Important"],
    WARNING: ["--read", "Warning"], CAUTION: ["--bad", "Caution"],
  };
  function markAlerts(root) {
    for (const q of root.querySelectorAll("blockquote")) {
      const first = q.querySelector("p");
      const m = first && first.innerHTML.match(/^\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*(<br>)?/);
      if (!m) continue;
      const [tone, word] = alerts[m[1]];
      first.innerHTML = first.innerHTML.slice(m[0].length);
      if (!first.textContent.trim()) first.remove();
      q.classList.add("alert");
      q.style.setProperty("--tone", `var(${tone})`);
      const title = document.createElement("p");
      title.className = "alert-title";
      title.innerHTML = `<svg aria-hidden="true"><use href="pages/icons.svg#info"/></svg>${word}`;
      q.prepend(title);
    }
  }

  // A copy button on each code block. A console block copies its commands, not their output.
  function addCopy(root) {
    for (const pre of root.querySelectorAll("pre")) {
      if (pre.closest(".hero") || pre.querySelector(".copy")) continue;
      const b = document.createElement("button");
      b.type = "button"; b.className = "copy"; b.textContent = "Copy";
      b.addEventListener("click", async () => {
        const code = pre.querySelector("code");
        let text = (code || pre).innerText;
        if ((pre.dataset.lang || "") === "console") {
          const commands = text.split("\n").filter((l) => l.startsWith("$ ")).map((l) => l.slice(2));
          if (commands.length) text = commands.join("\n");
        }
        try { await navigator.clipboard.writeText(text.trimEnd()); b.textContent = "Copied"; b.classList.add("done"); }
        catch { b.textContent = "Select and copy"; }
        setTimeout(() => { b.textContent = "Copy"; b.classList.remove("done"); }, 1500);
      });
      pre.append(b);
    }
  }

  // How a case ended, alone in a table cell, is a badge in its status colour, with its word.
  const tones = { "handled": "--merge", "flagged": "--edit", "same as git": "--soft", "not handled": "--bad",
    "built": "--merge", "not built": "--soft", "not verified": "--run", "pending": "--soft" };
  function addBadges(root) {
    for (const td of root.querySelectorAll("td")) {
      const word = td.textContent.trim();
      const tone = tones[word.toLowerCase()];
      if (!tone || td.children.length) continue;
      td.textContent = "";
      const b = document.createElement("span");
      b.className = "badge"; b.style.setProperty("--tone", `var(${tone})`); b.textContent = word;
      td.append(b);
    }
  }

  // A short inline command or flag is not broken across lines at its hyphens.
  function keepShortCode(root) {
    for (const c of root.querySelectorAll(":not(pre) > code")) {
      if (c.textContent.length <= 28) c.style.whiteSpace = "nowrap";
    }
  }

  // Previous and next page, in the sidebar's order, and where to edit this one.
  function addFoot(root, vm) {
    const links = [...document.querySelectorAll(".sidebar-nav a")]
      .filter((a) => a.getAttribute("href") && a.getAttribute("href").startsWith("#/") && !a.getAttribute("href").includes("?id="));
    const seen = new Set();
    const pages = links.filter((a) => { const h = a.getAttribute("href"); if (seen.has(h)) return false; seen.add(h); return true; });
    const here = "#" + vm.route.path;
    const i = pages.findIndex((a) => a.getAttribute("href") === here);
    const nav = document.createElement("nav");
    nav.className = "pager"; nav.setAttribute("aria-label", "Previous and next page");
    if (i > 0) nav.innerHTML += `<a class="prev" href="${pages[i - 1].getAttribute("href")}"><small>Previous</small>${pages[i - 1].textContent}</a>`;
    if (i >= 0 && i < pages.length - 1) nav.innerHTML += `<a class="next" href="${pages[i + 1].getAttribute("href")}"><small>Next</small>${pages[i + 1].textContent}</a>`;
    if (nav.children.length) root.append(nav);
    const file = vm.route.file || "README.md";
    const foot = document.createElement("div");
    foot.className = "page-foot";
    foot.innerHTML = `<a class="edit" href="${repo}/edit/main/docs/${file}">Edit this page on GitHub</a>` +
      `<a href="${repo}/releases/latest">Latest release</a><a href="llms.txt">llms.txt</a>` +
      `<a href="${repo}/blob/main/CHANGELOG.md">Changelog</a><a href="${repo}/blob/main/LICENSE">MIT licence</a>`;
    root.append(foot);
  }

  // Heading ids. docsify makes an id from a heading's text, puts "_" before one that starts with
  // a digit, and reads a plain apostrophe as "39". So headings are given a typographic apostrophe,
  // and a link to a heading that starts with a digit is pointed at the "_" form, here, on first load,
  // and in the old pages' redirects. Links such as scenarios.md#5-an-agent... then keep working.
  const digitId = (id) => (/^[0-9]/.test(id) ? "_" + id : id);
  function fixIds(md) {
    let fence = false;
    return md.split("\n").map((line) => {
      if (/^\s*(```|~~~)/.test(line)) fence = !fence;
      if (fence) return line;
      if (/^#{1,6}\s/.test(line)) line = line.replace(/(\w)'(\w)/g, "$1\u2019$2");
      return line
        .replace(/(\]\([^)#\s]*\.md)#([0-9][^)\s]*)/g, (_, page, id) => `${page}#_${id}`)
        .replace(/(\?id=)([0-9][^"'&\s)]*)/g, (_, k, id) => `${k}_${id}`);
    }).join("\n");
  }
  const first = location.hash.match(/^(#\/[^?]*\?id=)([0-9].*)$/);
  if (first) history.replaceState(null, "", first[1] + "_" + first[2]);

  // The bar along the top, as on a GitHub repository: the name, search, and the main sections.
  const sections = [
    ["Docs", "#/intro", /^\/(intro|vocabulary|usage|design)?$/],
    ["Use cases", "#/examples/README", /^\/examples\//],
    ["Architecture", "#/layers/README", /^\/layers\//],
    ["Reference", "#/rules", /^\/(rules|scenarios|benchmarks|status)$/],
  ];
  function addTopbar() {
    const bar = document.createElement("header");
    bar.className = "topbar";
    bar.innerHTML = `<button class="menu" type="button" aria-label="Pages"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M1 3h14M1 8h14M1 13h14" stroke="currentColor" stroke-width="1.5"/></svg></button>
      <a class="brand" href="#/"><img src="pages/logo.svg" alt="">quilt</a>
      <nav class="sections" aria-label="Sections">${sections.map(([w, h]) => `<a href="${h}">${w}</a>`).join("")}</nav>
      <div class="find"></div>
      <nav class="ends" aria-label="Elsewhere"><a href="pages/index.html">Replays</a><a href="${repo}">GitHub</a></nav>`;
    document.body.prepend(bar);
    bar.querySelector(".menu").addEventListener("click", (e) => { e.stopPropagation(); document.body.classList.toggle("nav-open"); });
    // A tap outside the open list of pages closes it.
    document.addEventListener("click", (e) => { if (!e.target.closest(".sidebar")) document.body.classList.remove("nav-open"); });
    const toc = document.createElement("nav");
    toc.className = "toc"; toc.setAttribute("aria-label", "On this page");
    document.body.append(toc);
  }
  function placeSearch() {
    const search = document.querySelector(".sidebar .search");
    const spot = document.querySelector(".topbar .find");
    if (search && spot && !spot.contains(search)) spot.append(search);
  }
  function markSection(path) {
    document.querySelectorAll(".topbar .sections a").forEach((a, i) => a.classList.toggle("here", sections[i][2].test(path)));
  }

  // "On this page", beside the page on a wide screen, with the section being read marked.
  let spy;
  function addToc(root) {
    const toc = document.querySelector(".toc");
    if (!toc) return;
    const heads = [...root.querySelectorAll("h2[id]")].filter((h) => !h.closest(".idea"));
    toc.innerHTML = heads.length < 2 ? "" : "<b>On this page</b>" + heads.map((h) =>
      `<a href="${location.hash.split("?")[0]}?id=${h.id}" data-id="${h.id}">${h.textContent.trim()}</a>`).join("");
    if (spy) removeEventListener("scroll", spy);
    spy = () => {
      let now = heads[0];
      for (const h of heads) if (h.getBoundingClientRect().top < 120) now = h;
      toc.querySelectorAll("a").forEach((a) => a.classList.toggle("here", !!now && a.dataset.id === now.id));
    };
    addEventListener("scroll", spy, { passive: true }); spy();
  }

  function quilt(hook, vm) {
    hook.mounted(addTopbar);
    hook.beforeEach((md) => fixIds(md));
    hook.doneEach(() => {
      const root = document.querySelector(".markdown-section");
      if (!root) return;
      document.body.classList.toggle("home", vm.route.path === "/");
      // Pictures load after docsify has scrolled to a heading and push it down; scroll again once they have.
      const want = new URLSearchParams(location.hash.split("?")[1] || "").get("id");
      if (want) Promise.all([...root.querySelectorAll("img")].map((i) => i.decode().catch(() => {})))
        .then(() => { const el = document.getElementById(want); if (el) el.scrollIntoView(); });
      else window.scrollTo(0, 0);
      // A table written with an empty header row ("| | |") is a list of facts: drop the empty row.
      for (const head of root.querySelectorAll("thead")) if (!head.textContent.trim()) head.remove();
      markAlerts(root); addCopy(root); addBadges(root); keepShortCode(root); addFoot(root, vm);
      placeSearch(); markSection(vm.route.path); addToc(root);
      document.body.classList.remove("nav-open");
      const h1 = root.querySelector("h1");
      document.title = vm.route.path === "/" ? "quilt" : `${h1 ? h1.textContent.replace(/#$/, "").trim() : ""} · quilt`;
    });
  }

  window.$docsify = window.$docsify || {};
  window.$docsify.plugins = [quilt].concat(window.$docsify.plugins || []);
})();
