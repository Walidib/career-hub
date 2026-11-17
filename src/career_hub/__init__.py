"""Personal career hub: recruiter booking, job tracker and DVA-C03 flashcards."""

# version("career-hub") reads the version of the installed package.
from importlib.metadata import version

from career_hub.app import create_app

# __version__ is the conventional name for a package's version.
__version__: str = version("career-hub")

# __all__ lists the names this package exports, so linters know these
# imports are used on purpose.
__all__ = ["__version__", "create_app"]
