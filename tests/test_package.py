from importlib.metadata import version

import career_hub


def test_version_matches_installed_metadata() -> None:
    assert career_hub.__version__ == version("career-hub")
