"""The documentation site: every page the sidebar lists exists, and every link, anchor and picture
on every page points at something real.

docsify draws the site in the browser from the Markdown under docs/, so there is no build to
catch a broken link. This test is that check.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
PAGES = sorted(p for p in DOCS.rglob("*.md") if not p.name.startswith("_"))
PUNCT = re.compile(r"""[ -⁯⸀-⹿\\'!"#$%&()*+,./:;<=>?@\[\]^`{|}~]""")


def slug(heading: str) -> str:
    """A heading's id as docsify makes it, without the "_" it puts before a leading digit."""
    custom = re.search(r":id=(\S+)\s*$", heading)
    if custom:
        return custom.group(1)
    text = re.sub(r"<[^>]+>", "", heading).strip().lower()
    text = re.sub(r"\s+", "-", PUNCT.sub("", text))
    return re.sub(r"-+", "-", text).strip("-")


def prose(page: Path) -> str:
    """A page's text outside fenced code blocks."""
    return re.sub(r"^(```|~~~).*?^\1", "", page.read_text(), flags=re.S | re.M)


def ids(page: Path) -> set[str]:
    return {slug(h) for h in re.findall(r"^#{1,6}\s+(.+)$", prose(page), flags=re.M)}


def target(route: str) -> Path:
    """The Markdown file a docsify route or a relative .md link names."""
    route = route.strip("/") or "README"
    path = DOCS / route
    if path.suffix != ".md":
        path = path.with_suffix(".md") if not path.is_dir() else path / "README.md"
    return path


def links(page: Path):
    """Each link on a page to another page of the site, as (route, anchor or None)."""
    text = prose(page)
    for href in re.findall(r"\]\(([^)\s]+)(?:\s+'[^']*')?\)", text):
        if re.match(r"[a-z]+:|#", href) or not href.split("#")[0].endswith(".md"):
            continue
        route, _, frag = href.partition("#")
        yield route, frag or None
    for route, frag in re.findall(r'href="#(/[^"?]*)(?:\?id=([^"]+))?"', text):
        yield route, frag or None


def test_the_sidebar_lists_pages_that_exist():
    sidebar = (DOCS / "_sidebar.md").read_text()
    routes = [r for r in re.findall(r"\]\(([^)\s]+)\)", sidebar) if not re.match(r"[a-z]+:", r)]
    assert routes, "the sidebar lists no pages"
    missing = [r for r in routes if not target(r).exists()]
    assert not missing, f"the sidebar lists pages that do not exist: {missing}"


def test_every_link_and_anchor_resolves():
    broken = []
    for page in PAGES:
        for route, frag in links(page):
            path = target(route)
            if not path.exists():
                broken.append(f"{page.relative_to(DOCS)}: {route} does not exist")
            elif frag and frag.lstrip("_") not in ids(path):
                broken.append(f"{page.relative_to(DOCS)}: {route} has no heading #{frag}")
    assert not broken, "broken links:\n" + "\n".join(broken)


def test_every_picture_exists():
    missing = []
    for page in PAGES:
        for src in re.findall(r'(?:src|srcset|href)="((?:img|pages)/[^"#]+)', page.read_text()):
            if not (DOCS / src).exists():
                missing.append(f"{page.relative_to(DOCS)}: {src}")
    assert not missing, "missing pictures:\n" + "\n".join(missing)


def test_every_picture_has_alt_text():
    bare = []
    for page in PAGES:
        for tag in re.findall(r"<img\b[^>]*>", page.read_text()):
            if "alt=" not in tag:
                bare.append(f"{page.relative_to(DOCS)}: {tag[:60]}")
    assert not bare, "pictures without alt text:\n" + "\n".join(bare)


def test_scripts_name_an_exact_version():
    html = (DOCS / "index.html").read_text()
    for url in re.findall(r'src="(https://[^"]+)"', html):
        assert re.search(r"@\d+\.\d+\.\d+/", url), f"{url} does not name an exact version"


def test_old_addresses_still_lead_to_their_page():
    for page in ("usage", "design", "rules", "scenarios", "benchmarks", "status"):
        stub = (DOCS / f"{page}.html").read_text()
        assert f"#/{page}" in stub, f"{page}.html does not send the reader to #/{page}"
