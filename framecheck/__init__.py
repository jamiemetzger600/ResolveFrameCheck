import os

VERSION = "1.5"


def version() -> str:
    """VERSION plus the git commit install.sh recorded (git clones only), e.g. 'v1.1 (ed14e71 2026-12-12)'."""
    try:
        with open(os.path.join(os.path.dirname(__file__), "BUILD")) as f:
            build = f.read().strip()
    except OSError:
        build = ""
    return "v%s (%s)" % (VERSION, build) if build else "v" + VERSION
