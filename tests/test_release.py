"""Release metadata agrees with itself, offline: version, CHANGELOG and README."""

from __future__ import annotations

import re
from pathlib import Path

import openai_agents_flashalpha

ROOT = Path(__file__).resolve().parent.parent
RELEASE = "0.1.2"


def _pyproject_version() -> str:
    # A plain read of the [project] table, so the test also runs on Python 3.10 (no tomllib).
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    project = text.split("[project]", 1)[1].split("\n[", 1)[0]
    match = re.search(r'^version\s*=\s*"([^"]+)"', project, flags=re.M)
    assert match, "no version in [project]"
    return match.group(1)


def test_pyproject_version_equals_dunder_version():
    assert _pyproject_version() == openai_agents_flashalpha.__version__ == RELEASE


def test_changelog_has_heading_for_this_version():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## \[([^\]]+)\]", changelog, flags=re.M)
    assert headings[0] == RELEASE  # newest first
    assert re.search(rf"^## \[{re.escape(RELEASE)}\] - \d{{4}}-\d{{2}}-\d{{2}}$", changelog, flags=re.M)


def test_changelog_says_earlier_versions_never_reached_pypi():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    entry = changelog.split(f"## [{RELEASE}]", 1)[1].split("\n## [", 1)[0]
    assert "first release on PyPI" in entry
    assert "0.1.0 and 0.1.1" in entry
    assert "neither ever reached PyPI" in entry
    assert "starts at 0.1.2" in entry
    for old in ("0.1.1", "0.1.0"):
        assert re.search(rf"^## \[{re.escape(old)}\] - \S+ \(not on PyPI\)$", changelog, flags=re.M), old


def test_readme_install_names_first_pypi_version():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    install = readme.split("## Install", 1)[1].split("\n## ", 1)[0]
    assert f"Version {RELEASE} is the first release on PyPI" in install
    # The Free quickstart still comes right after Install.
    assert readme.index("## Install") < readme.index("## Quickstart (Free key)") < readme.index("## Tracing")
