"""CV and portfolio content, loaded from files and validated at start-up.

The content lives in `content/` inside the package, so it ships with the code:

- `cv.yaml`: profile, experience, skills, certifications, education, links.
- `projects/<slug>.md`: one Markdown file per project. Each starts with YAML
  "front matter" between two `---` lines (title, summary, tech …), followed by
  the write-up in Markdown. The file name, without `.md`, is the page's slug.

Any mistake (a missing field, a misspelled key, a badly formatted date) stops
the app at start-up with a message naming the file and the field, instead of
showing a broken page later.
"""

from __future__ import annotations

import re  # regular expressions, for checking text patterns
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path  # Path("a") / "b" joins paths; .read_text() reads a file
from typing import Annotated, Literal

import yaml  # PyYAML: reads YAML files into Python dicts and lists
from flask import Flask, current_app
from markdown_it import MarkdownIt  # turns Markdown into HTML

# Markup marks a string as safe HTML, so Jinja doesn't escape it again.
from markupsafe import Markup

# Pydantic checks data against type hints and explains what's wrong:
# - BaseModel: classes whose fields are validated when an object is created.
# - ConfigDict: model options. Field: per-field limits such as min_length.
# - AfterValidator: runs our own check after the type check passes.
# - HttpUrl: a string that must be an http(s) URL.
# - model_validator: a check that looks at several fields together.
# - ValidationError: raised with a list of every problem found.
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    ValidationError,
    model_validator,
)

CONTENT_KEY = "career_hub.content"
# files("career_hub") is the installed package folder; Path(str(...)) turns it
# into a normal filesystem path.
DEFAULT_CONTENT_DIR = Path(str(files("career_hub") / "content"))

# Lower-case letters, digits and single hyphens, e.g. "career-hub".
SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
YEAR_MONTH_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
# Front matter: "---", YAML, "---", then the Markdown body. re.DOTALL lets "."
# match line breaks; (?P<name>…) names each captured part.
FRONT_MATTER_PATTERN = re.compile(r"\A---\n(?P<meta>.*?)\n---\n(?P<body>.*)\Z", re.DOTALL)

# CommonMark Markdown with raw HTML turned off: content can't inject tags.
_markdown = MarkdownIt("commonmark", {"html": False})


class ContentError(Exception):
    """A content file is missing or invalid. The message names the file and field."""


def render_markdown(text: str) -> Markup:
    """Turn Markdown into HTML that Jinja can output as-is."""
    # Safe to mark as Markup because raw HTML in the Markdown is disabled.
    return Markup(_markdown.render(text))  # noqa: S704


def render_markdown_inline(text: str) -> Markup:
    """Markdown for a single line, such as **bold** and *italic*, without a <p> around it."""
    return Markup(_markdown.renderInline(text))  # noqa: S704


def _year_month(value: str) -> str:
    """Accept dates written as YYYY-MM, such as 2024-03."""
    if not YEAR_MONTH_PATTERN.match(value):
        msg = "use the format YYYY-MM, for example 2024-03"
        # Pydantic turns a ValueError raised here into a validation error.
        raise ValueError(msg)
    return value


# Annotated[type, extra…] attaches extra rules to a type, so these names can
# be reused as field types below.
NonEmpty = Annotated[str, Field(min_length=1)]
YearMonth = Annotated[str, AfterValidator(_year_month)]


class ContentModel(BaseModel):
    """Shared options for every content model."""

    # frozen: objects can't be changed after loading.
    # extra="forbid": unknown keys are errors, which catches typos ("titel:")
    #   and keeps out fields we deliberately don't support, such as a phone number.
    # str_strip_whitespace: spaces around text values are removed.
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)


class Link(ContentModel):
    """A labelled link, such as a GitHub or LinkedIn profile."""

    label: NonEmpty
    url: HttpUrl


class KeyFact(ContentModel):
    """A headline number for the home page, such as "+5%" / "donation conversion"."""

    # Field(max_length=…) keeps the value short enough to show large.
    value: NonEmpty = Field(max_length=12)
    label: NonEmpty


class Profile(ContentModel):
    """Who the CV is about. No phone number or home address: the site is public."""

    name: NonEmpty
    headline: NonEmpty
    location: str | None = None  # a city or region, if you want to show one
    summary: NonEmpty  # Markdown, shown on the CV page

    # Shown on the home page; all optional.
    home_statement: str | None = None  # the big line under the name; the name alone if unset
    home_headline: str | None = None  # the home page's lead line; the CV headline if unset
    intro: str | None = None  # Markdown: a short, friendly introduction
    # max_length=5: the home page shows them in one row on wide screens.
    key_facts: list[KeyFact] = Field(default_factory=list, max_length=5)
    currently: list[NonEmpty] = Field(default_factory=list)  # inline Markdown


class RoleProject(ContentModel):
    """A project within a job, with its own highlights (as on a CV)."""

    name: NonEmpty
    highlights: list[NonEmpty] = Field(min_length=1)


class Role(ContentModel):
    """One job in the experience section.

    Highlights may use inline Markdown, such as **bold** lead-ins. A role can
    list highlights directly, group them by project, or both.
    """

    title: NonEmpty
    organisation: NonEmpty
    # `X | None = None` makes a field optional: it may be left out.
    location: str | None = None
    start: YearMonth
    end: YearMonth | None = None  # leave out for a current role
    # default_factory=list gives each object its own new empty list.
    highlights: list[NonEmpty] = Field(default_factory=list)
    projects: list[RoleProject] = Field(default_factory=list)

    # mode="after": runs once every field has passed its own checks.
    @model_validator(mode="after")
    def _end_not_before_start(self) -> Role:
        """Reject roles that end before they start."""
        # YYYY-MM strings sort in date order, so a string comparison works.
        if self.end is not None and self.end < self.start:
            msg = f"end ({self.end}) is before start ({self.start})"
            raise ValueError(msg)
        return self


class PersonalProject(ContentModel):
    """A project of my own, shown on the CV above the work experience.

    Like a role, but with the technologies used and a link instead of an
    employer. The name and highlights may use inline Markdown (**bold**).
    """

    name: NonEmpty
    start: YearMonth
    end: YearMonth | None = None  # leave out while it's ongoing
    stack: str | None = None  # the technologies, as one line
    url: HttpUrl | None = None  # e.g. the GitHub repository
    highlights: list[NonEmpty] = Field(default_factory=list)


class SkillGroup(ContentModel):
    """A named group of skills, such as "Languages"."""

    name: NonEmpty
    skills: list[NonEmpty] = Field(min_length=1)


class Certification(ContentModel):
    """A certification, earned or still being worked on."""

    name: NonEmpty  # inline Markdown, so part of it can be **bold**
    issuer: str | None = None  # leave out when the name says it all
    # Literal["a", "b"]: the value must be exactly one of these strings.
    status: Literal["earned", "in progress", "planned"]
    # ge / le: greater-or-equal / less-or-equal limits.
    year: int | None = Field(default=None, ge=1990, le=2100)
    # A page where anyone can verify it, such as a Coursera or Credly link.
    url: HttpUrl | None = None
    details: str | None = None  # e.g. what the courses covered


class Education(ContentModel):
    """A qualification. Set start_year as well as year to show a range."""

    qualification: NonEmpty  # inline Markdown, so it can be **bold**
    institution: NonEmpty
    start_year: int | None = Field(default=None, ge=1950, le=2100)
    year: int | None = Field(default=None, ge=1950, le=2100)


class CV(ContentModel):
    """Everything in cv.yaml."""

    profile: Profile
    experience: list[Role] = Field(default_factory=list)
    skills: list[SkillGroup] = Field(default_factory=list)
    # Personal projects, under their own heading (e.g. "Python project").
    personal_projects_heading: NonEmpty = "Projects"
    personal_projects: list[PersonalProject] = Field(default_factory=list)
    # One list, in the order to show it, mixing qualifications and
    # certifications. `A | B`: each item must match one of the two models;
    # Pydantic tells them apart by their fields (qualification vs name).
    education_and_certifications: list[Education | Certification] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)


class ProjectMeta(ContentModel):
    """The front matter at the top of a project file."""

    title: NonEmpty
    summary: NonEmpty
    status: Literal["planned", "in progress", "complete"]
    tech: list[NonEmpty] = Field(min_length=1)
    # Who I built it for, when it was part of a job (e.g. "Catch Digital");
    # leave it out for a personal project. Shown on the cards and the page.
    employer: NonEmpty | None = None
    repository: HttpUrl | None = None
    demo: HttpUrl | None = None
    featured: bool = False
    order: int = 100  # lower numbers are listed first


# @dataclass writes the boring class methods for us from the fields listed
# below: __init__ (so Name(a, b) works), __repr__ (a readable print-out) and
# __eq__ (two objects with equal fields compare equal).
# frozen=True: the object can't be changed after it's created; assigning to a
#   field raises an error. Safe to share between requests, and usable as a
#   dict key or in a set (as long as its fields can be too).
# slots=True: stores the fields in fixed "slots" instead of a per-object dict,
#   so objects use less memory, and a misspelled attribute raises an error
#   instead of silently creating a new one.
@dataclass(frozen=True, slots=True)
class Project:
    """A loaded project: its slug, front matter and the write-up as HTML."""

    slug: str
    meta: ProjectMeta
    body_html: Markup


# The same options as Project above: generated methods, read-only, fixed slots.
@dataclass(frozen=True, slots=True)
class Content:
    """All site content: the CV and the projects, in display order."""

    cv: CV
    # tuple[Project, ...]: a tuple of any length (tuples can't be changed).
    projects: tuple[Project, ...]

    def project(self, slug: str) -> Project | None:
        """The project with this slug, or None."""
        # next(generator, default) returns the first match, or the default.
        return next((p for p in self.projects if p.slug == slug), None)


def load_content(directory: Path) -> Content:
    """Load and validate everything in `directory`. Raises ContentError on any problem."""
    cv = _validate(CV, _read_yaml(directory / "cv.yaml"), "cv.yaml")
    projects = _load_projects(directory / "projects")
    return Content(cv=cv, projects=projects)


def _read_yaml(path: Path) -> object:
    """Read a YAML file, turning file and syntax problems into ContentError."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        msg = f"{path.name}: file not found in {path.parent}"
        raise ContentError(msg) from None
    try:
        # safe_load only builds plain data (dicts, lists, strings, numbers),
        # never arbitrary Python objects, so a content file can't run code.
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        msg = f"{path.name}: invalid YAML: {exc}"
        raise ContentError(msg) from None


def _validate[M: ContentModel](model: type[M], data: object, source: str) -> M:
    """Check `data` against `model`, listing every problem with its location.

    `[M: ContentModel]` is a type parameter: the function returns an instance
    of whichever model class it was given (CV in, CV out).
    """
    try:
        # model_validate checks the data and builds the model object.
        return model.model_validate(data)
    except ValidationError as exc:
        # Each error has a location, such as ("experience", 0, "start"), and a
        # message. Join the location with dots: "experience.0.start".
        problems = [
            f"  - {'.'.join(str(part) for part in error['loc']) or '(top level)'}: {error['msg']}"
            for error in exc.errors()
        ]
        msg = f"{source} is invalid:\n" + "\n".join(problems)
        raise ContentError(msg) from None


def _load_projects(directory: Path) -> tuple[Project, ...]:
    """Load every projects/*.md file, sorted by `order`, then by title."""
    if not directory.is_dir():
        return ()
    projects = [_load_project(path) for path in sorted(directory.glob("*.md"))]
    # sorted(key=…) sorts by the value the key function returns: here a tuple,
    # so projects with the same order are sorted by title.
    return tuple(sorted(projects, key=lambda p: (p.meta.order, p.meta.title.lower())))


def _load_project(path: Path) -> Project:
    """Split one project file into front matter and Markdown, and validate both."""
    source = f"projects/{path.name}"
    # .stem is the file name without its extension: "career-hub.md" -> "career-hub".
    slug = path.stem
    if not SLUG_PATTERN.match(slug):
        msg = f"{source}: file name must be lower-case letters, digits and hyphens"
        raise ContentError(msg)

    match = FRONT_MATTER_PATTERN.match(path.read_text(encoding="utf-8"))
    if match is None:
        msg = f"{source}: must start with front matter between two '---' lines"
        raise ContentError(msg)

    try:
        # match["meta"] is the text captured by the (?P<meta>…) group.
        data = yaml.safe_load(match["meta"])
    except yaml.YAMLError as exc:
        msg = f"{source}: invalid YAML in front matter: {exc}"
        raise ContentError(msg) from None

    meta = _validate(ProjectMeta, data, source)
    body = match["body"].strip()
    if not body:
        msg = f"{source}: the write-up after the front matter is empty"
        raise ContentError(msg)
    return Project(slug=slug, meta=meta, body_html=render_markdown(body))


# Short month names, indexed by month number. Index 0 is unused, so that
# MONTH_NAMES[3] is "Mar".
MONTH_NAMES = (
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def format_year_month(value: str) -> str:
    """Turn "2024-03" into "Mar 2024" for display."""
    # .split("-") breaks the string at the hyphen; unpacking puts the two parts
    # into `year` and `month` in one step.
    year, month = value.split("-")
    return f"{MONTH_NAMES[int(month)]} {year}"


def get_content() -> Content:
    """The content of the running app."""
    content: Content = current_app.extensions[CONTENT_KEY]
    return content


def init_app(app: Flask, content: Content) -> None:
    """Store the content on the app and add its template filters."""
    app.extensions[CONTENT_KEY] = content
    # A template filter is a function used after `|` in a template:
    # {{ cv.profile.summary | markdown }} and {{ role.start | month_year }}.
    app.add_template_filter(render_markdown, "markdown")
    app.add_template_filter(format_year_month, "month_year")
    # {{ highlight | markdown_inline }}: **bold** without wrapping paragraphs.
    app.add_template_filter(render_markdown_inline, "markdown_inline")
