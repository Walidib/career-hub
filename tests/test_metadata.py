"""Page titles, descriptions, Open Graph tags, canonical links and robots tags."""

import html
import re
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from career_hub import create_app
from career_hub.config import ConfigError, Environment, Settings
from career_hub.db import Database
from tests.test_content import VALID_PROJECT, write_content

PUBLIC_PAGES = ["/", "/cv", "/projects", "/projects/career-hub"]


def page_html(client: FlaskClient, path: str) -> str:
    """GET a page and return its HTML (any status)."""
    return client.get(path).get_data(as_text=True)


def title_of(page: str) -> str:
    """The text of the page's <title>."""
    match = re.search(r"<title>(.*?)</title>", page)
    assert match, "no <title>"
    return html.unescape(match.group(1))


def meta(page: str, key: str) -> str | None:
    """The content of <meta name=KEY> or <meta property=KEY>, or None if absent."""
    # (?:name|property) matches either attribute name without capturing it.
    match = re.search(rf'<meta (?:name|property)="{re.escape(key)}" content="([^"]*)">', page)
    return html.unescape(match.group(1)) if match else None


def canonical_of(page: str) -> str | None:
    """The href of <link rel="canonical">, or None."""
    match = re.search(r'<link rel="canonical" href="([^"]*)">', page)
    return match.group(1) if match else None


# --- the done-when check ------------------------------------------------------


def test_every_public_page_has_its_own_title_and_description(client: FlaskClient) -> None:
    """No two public pages share a title or a description, and none is empty."""
    pages = [page_html(client, path) for path in PUBLIC_PAGES]
    titles = [title_of(page) for page in pages]
    descriptions = [meta(page, "description") for page in pages]

    assert all(titles)
    assert all(descriptions)
    # A set drops duplicates, so equal lengths mean every value is different.
    assert len(set(titles)) == len(PUBLIC_PAGES)
    assert len(set(descriptions)) == len(PUBLIC_PAGES)


@pytest.mark.parametrize(
    ("path", "title"),
    [
        ("/", "Walid Ibrahim"),
        ("/cv", "CV · Walid Ibrahim"),
        ("/projects", "Projects · Walid Ibrahim"),
        ("/projects/career-hub", "Career hub · Walid Ibrahim"),
    ],
)
def test_page_titles(client: FlaskClient, path: str, title: str) -> None:
    """Each public page's title, with the site name last."""
    assert title_of(page_html(client, path)) == title


# --- Open Graph -----------------------------------------------------------------


@pytest.mark.parametrize("path", PUBLIC_PAGES)
def test_open_graph_matches_the_page(client: FlaskClient, path: str) -> None:
    """Link previews show the same title and description as the page itself."""
    page = page_html(client, path)

    assert meta(page, "og:title") == title_of(page)
    assert meta(page, "og:description") == meta(page, "description")
    assert meta(page, "og:url") == canonical_of(page) == f"http://localhost{path}"
    assert meta(page, "og:site_name") == "Walid Ibrahim"
    assert meta(page, "twitter:card") == "summary_large_image"


@pytest.mark.parametrize(
    ("path", "og_type"),
    [
        ("/", "website"),
        ("/projects", "website"),
        ("/cv", "profile"),
        ("/projects/career-hub", "article"),
    ],
)
def test_open_graph_types(client: FlaskClient, path: str, og_type: str) -> None:
    """The CV is a profile, project pages are articles, the rest are website pages."""
    assert meta(page_html(client, path), "og:type") == og_type


def test_preview_image_is_absolute_and_served(client: FlaskClient) -> None:
    """og:image is a full URL to a 1200x630 PNG that the app actually serves."""
    page = page_html(client, "/")
    image_url = meta(page, "og:image")

    # The ?v=<hash> suffix comes from static URL versioning (serving.py).
    assert image_url is not None
    assert re.fullmatch(r"http://localhost/static/img/og-default\.png\?v=[0-9a-f]{12}", image_url)
    assert meta(page, "og:image:width") == "1200"
    assert meta(page, "og:image:height") == "630"
    response = client.get("/static/img/og-default.png")
    assert response.status_code == 200
    assert response.mimetype == "image/png"
    response.close()


def test_canonical_url_drops_the_query_string(client: FlaskClient) -> None:
    """?utm_source=… and similar don't create a second "official" address."""
    page = page_html(client, "/cv?utm_source=linkedin")

    assert canonical_of(page) == "http://localhost/cv"


def test_site_url_is_used_for_absolute_links(
    tmp_path: Path, database_url: str, database: Database
) -> None:
    """With SITE_URL set, links point at the public address, not the request's host."""
    settings = Settings(
        environment=Environment.TESTING,
        secret_key="test",
        database_url=database_url,
        site_url="https://walid.example",
    )
    page = page_html(create_app(settings, database=database).test_client(), "/cv")

    assert canonical_of(page) == "https://walid.example/cv"
    assert (meta(page, "og:image") or "").startswith(
        "https://walid.example/static/img/og-default.png?v="
    )


def test_quotes_in_titles_dont_break_the_tags(
    tmp_path: Path, database_url: str, database: Database
) -> None:
    """A title with quotes is escaped inside the meta tag's attribute."""
    write_content(
        tmp_path, projects={"q.md": VALID_PROJECT.replace("Example project", 'The "Q" one')}
    )
    settings = Settings(
        environment=Environment.TESTING,
        secret_key="test",
        database_url=database_url,
        content_dir=tmp_path,
    )
    page = page_html(create_app(settings, database=database).test_client(), "/projects/q")

    assert meta(page, "og:title") == 'The "Q" one · Walid Ibrahim'


# --- search engines --------------------------------------------------------------


@pytest.mark.parametrize("path", PUBLIC_PAGES)
def test_public_pages_can_be_indexed(client: FlaskClient, path: str) -> None:
    """Public pages have no noindex tag."""
    assert meta(page_html(client, path), "robots") is None


@pytest.mark.parametrize("path", ["/sign-in", "/does-not-exist"])
def test_private_and_error_pages_are_noindex(client: FlaskClient, path: str) -> None:
    """Sign-in and error pages ask search engines not to list them."""
    assert meta(page_html(client, path), "robots") == "noindex"


def test_dashboard_is_noindex(owner_client: FlaskClient) -> None:
    """The owner's dashboard is kept out of search results too."""
    assert meta(page_html(owner_client, "/owner/"), "robots") == "noindex"


# --- the SITE_URL setting -----------------------------------------------------------


def test_site_url_setting() -> None:
    """SITE_URL is optional, loses its trailing slash, and must be http(s)."""
    assert Settings.from_env({}).site_url is None
    assert Settings.from_env({"SITE_URL": "https://walid.example/"}).site_url == (
        "https://walid.example"
    )
    with pytest.raises(ConfigError, match="SITE_URL must start with"):
        Settings.from_env({"SITE_URL": "walid.example"})


def test_site_url_falls_back_to_renders_address() -> None:
    """On Render, RENDER_EXTERNAL_URL fills in for SITE_URL; SITE_URL still wins."""
    render = {"RENDER_EXTERNAL_URL": "https://walid-ibrahim.onrender.com"}
    assert Settings.from_env(render).site_url == "https://walid-ibrahim.onrender.com"
    assert Settings.from_env({**render, "SITE_URL": "https://walid.example"}).site_url == (
        "https://walid.example"
    )
