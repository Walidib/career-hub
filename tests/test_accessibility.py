"""Automated accessibility checks (WCAG 2.2 AA), without a browser.

Two kinds of check:

- Colour contrast: the design tokens in main.css are read, and every pair of
  text and background colours the stylesheet uses is checked against the
  WCAG minimums, in light and dark mode. A colour change that makes text hard
  to read fails here.
- Page structure: every page is parsed and checked for the things a screen
  reader or keyboard user depends on: a language, one <h1>, headings that
  don't skip levels, labelled form fields, links and buttons with names,
  images with alt text, unique ids, and a working skip link.

These catch regressions; they don't replace checking with a keyboard and a
screen reader (docs/design.md lists the manual checks).
"""

import re
from collections import Counter
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from career_hub.booking import public_views

CSS = Path(__file__).parent.parent / "src/career_hub/static/css/main.css"

# --- colour contrast --------------------------------------------------------------------


def _tokens(block: str) -> dict[str, str]:
    """The `--name: #hex;` colour tokens in a block of CSS, as {name: hex}."""
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;", block))


def themes() -> dict[str, dict[str, str]]:
    """The light tokens, and the dark ones (light values, overridden by dark)."""
    css = CSS.read_text()
    light = _tokens(css.split("@media (prefers-color-scheme: dark)")[0])
    # The dark block runs from the media query to the end of its :root { … }.
    dark_block = css.split("@media (prefers-color-scheme: dark)")[1].split("}\n}")[0]
    return {"light": light, "dark": {**light, **_tokens(dark_block)}}


def luminance(colour: str) -> float:
    """Relative luminance of a #rrggbb colour, as WCAG defines it."""
    # int(…, 16) reads two hex digits; / 255 scales them to 0 to 1.
    channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    red, green, blue = linear
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first: str, second: str) -> float:
    """The contrast ratio between two colours, from 1 (none) to 21 (black on white)."""
    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


# (foreground, background, minimum ratio). 4.5:1 is the AA minimum for text,
# 3:1 for the edges of form controls and other non-text parts (WCAG 1.4.11).
PAIRS = [
    *[
        (text, background, 4.5)
        for text in ("text", "muted", "accent")
        for background in ("bg", "surface", "subtle")
    ],
    ("accent-hover", "bg", 4.5),
    ("accent-contrast", "accent", 4.5),
    ("accent-contrast", "accent-hover", 4.5),
    ("accent-soft-text", "accent-soft", 4.5),
    ("text", "accent-soft", 4.5),  # hovered choices and calendar days
    ("success-text", "success-bg", 4.5),
    ("error-text", "error-bg", 4.5),
    ("error-text", "surface", 4.5),
    ("surface", "danger", 4.5),  # text on the "Cancel this call" button
    ("surface", "error-text", 4.5),  # …and when it's hovered
    ("control", "surface", 3),
    ("control", "bg", 3),
    ("accent", "surface", 3),  # outlines of days with free times
]


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize(("foreground", "background", "minimum"), PAIRS)
def test_colour_contrast(theme: str, foreground: str, background: str, minimum: float) -> None:
    """Each colour pair meets its WCAG AA minimum, in light and dark mode."""
    colours = themes()[theme]

    ratio = contrast(colours[foreground], colours[background])

    assert ratio >= minimum, f"{foreground} on {background}: {ratio:.2f}:1 < {minimum}:1"


def test_body_text_meets_aaa() -> None:
    """Body text goes further, past the 7:1 of AAA, on the page and on cards."""
    for colours in themes().values():
        assert contrast(colours["text"], colours["bg"]) >= 7
        assert contrast(colours["text"], colours["surface"]) >= 7


def test_contrast_helper_matches_known_values() -> None:
    """Black on white is 21:1, and a colour on itself is 1:1."""
    assert round(contrast("#000000", "#ffffff"), 1) == 21.0
    assert contrast("#2350c8", "#2350c8") == 1


# --- page structure ---------------------------------------------------------------------


class PageAudit(HTMLParser):
    """Collects what the structure checks need while reading a page's HTML.

    HTMLParser calls handle_starttag, handle_data and handle_endtag as it
    meets each part of the document; these methods record what they see.
    """

    def __init__(self) -> None:
        """Start with nothing found."""
        super().__init__()
        self.lang: str | None = None
        self.headings: list[int] = []  # the level of each heading, in order
        self.ids: Counter[str] = Counter()
        self.labelled: set[str] = set()  # ids named by <label for="…">
        self.fields: list[tuple[str, dict[str, str | None]]] = []  # (id or "", attributes)
        self.images_without_alt = 0
        self.unnamed: list[str] = []  # links and buttons with no accessible name
        self.skip_target: str | None = None
        # Open elements whose text is being collected: [tag, attributes, text so far].
        self._open: list[list[object]] = []
        self._label_depth = 0  # >0 while inside a <label>

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Record each element's attributes as it starts."""
        attributes = dict(attrs)
        if element_id := attributes.get("id"):
            self.ids[element_id] += 1
        if tag == "html":
            self.lang = attributes.get("lang")
        elif re.fullmatch(r"h[1-6]", tag):
            self.headings.append(int(tag[1]))
        elif tag == "img" and attributes.get("alt") is None:
            self.images_without_alt += 1
        elif tag == "label":
            self._label_depth += 1
            if target := attributes.get("for"):
                self.labelled.add(target)
        elif tag in ("input", "select", "textarea"):
            hidden = attributes.get("type") in ("hidden", "submit", "button")
            if not hidden:
                # Inside a <label>, the label names the field.
                if self._label_depth:
                    attributes["aria-label"] = attributes.get("aria-label") or "(wrapped)"
                self.fields.append((attributes.get("id") or "", attributes))
        if tag == "a" and "skip-link" in (attributes.get("class") or ""):
            self.skip_target = (attributes.get("href") or "").lstrip("#")
        if tag in ("a", "button"):
            self._open.append([tag, attributes, ""])

    def handle_data(self, data: str) -> None:
        """Add text to every open link or button (their names come from it)."""
        for element in self._open:
            element[2] = str(element[2]) + data

    def handle_endtag(self, tag: str) -> None:
        """When a link or button ends, check it had a name."""
        if tag == "label":
            self._label_depth -= 1
        if tag in ("a", "button") and self._open:
            _, attributes, text = self._open.pop()
            assert isinstance(attributes, dict)
            if not str(text).strip() and not attributes.get("aria-label"):
                self.unnamed.append(f"<{tag} {attributes}>")


def audit(html: str) -> PageAudit:
    """Parse a page and return what was found."""
    page = PageAudit()
    page.feed(html)
    return page


def check_structure(html: str) -> list[str]:
    """Every structural problem on a page, as readable messages (empty if none)."""
    page = audit(html)
    problems = []
    if page.lang != "en":
        problems.append(f"<html lang> is {page.lang!r}, not 'en'")
    if page.headings.count(1) != 1:
        problems.append(f"{page.headings.count(1)} <h1> elements, not 1")
    # zip(a, a[1:]) pairs each heading with the next one.
    for before, after in zip(page.headings, page.headings[1:], strict=False):
        if after > before + 1:
            problems.append(f"heading level skips from h{before} to h{after}")
    problems += [f"id {i!r} is used {n} times" for i, n in page.ids.items() if n > 1]
    for field_id, attributes in page.fields:
        named = field_id in page.labelled or attributes.get("aria-label")
        if not named and not attributes.get("aria-labelledby"):
            problems.append(f"form field without a label: {attributes}")
    if page.images_without_alt:
        problems.append(f"{page.images_without_alt} image(s) without alt text")
    problems += [f"no accessible name: {element}" for element in page.unnamed]
    if page.skip_target not in page.ids:
        problems.append(f"skip link points to #{page.skip_target}, which doesn't exist")
    return problems


# 1 July 2031 is a Tuesday with free times, seen from a Saturday morning before it.
NOW = datetime(2031, 6, 28, 9, tzinfo=UTC)
START = "2031-07-01T09:00:00%2B00:00"

PUBLIC_PAGES = [
    "/",
    "/cv",
    "/projects",
    "/projects/career-hub",
    "/projects/wwf-donations-platform",
    "/book/",
    "/book/?length=30",
    "/book/?length=30&date=2031-07-01",
    f"/book/details?length=30&start={START}",
    "/sign-in",
    "/no-such-page",  # the 404 page
]

OWNER_PAGES = ["/owner/", "/owner/availability/", "/owner/bookings/"]


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fixed "now", so the booking pages show the same days every run."""
    monkeypatch.setattr(public_views, "utc_now", lambda: NOW)


@pytest.mark.parametrize("path", PUBLIC_PAGES)
def test_public_page_structure(client: FlaskClient, path: str) -> None:
    """Each public page passes every structure check."""
    html = client.get(path).get_data(as_text=True)

    assert check_structure(html) == []


@pytest.mark.parametrize("path", OWNER_PAGES)
def test_owner_page_structure(owner_client: FlaskClient, path: str) -> None:
    """The owner's private pages pass the same checks."""
    html = owner_client.get(path).get_data(as_text=True)

    assert check_structure(html) == []


@pytest.mark.parametrize(
    ("html", "problem"),
    [
        ('<html lang="fr"><h1>A</h1>', "<html lang> is 'fr'"),
        ('<html lang="en"><h1>A</h1><h1>B</h1>', "2 <h1> elements"),
        ('<html lang="en"><h1>A</h1><h3>B</h3>', "skips from h1 to h3"),
        ('<html lang="en"><h1>A</h1><input id="x" type="text">', "without a label"),
        ('<html lang="en"><h1>A</h1><a href="/"></a>', "no accessible name"),
        ('<html lang="en"><h1>A</h1><img src="x.png">', "without alt text"),
        ('<html lang="en"><h1 id="a">A</h1><p id="a"></p>', "id 'a' is used 2 times"),
        ('<html lang="en"><h1>A</h1><a class="skip-link" href="#main">Skip</a>', "#main"),
    ],
)
def test_structure_checks_catch_problems(html: str, problem: str) -> None:
    """Each check really fails on a broken page (so a passing page means something)."""
    assert any(problem in message for message in check_structure(html))


def test_labelled_and_wrapped_fields_pass() -> None:
    """A field named by <label for>, or wrapped in a <label>, counts as labelled."""
    html = (
        '<html lang="en"><a class="skip-link" href="#main">Skip</a><h1 id="main">A</h1>'
        '<label for="n">Name</label><input id="n" type="text">'
        '<label><input type="radio" name="t"> 10:00</label>'
        '<input type="hidden" name="csrf_token">'
    )
    assert check_structure(html) == []
