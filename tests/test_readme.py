"""The README's Python examples parse and import only names that exist.

Nothing here runs README text: the quickstart is kept below as a literal copy,
checked to equal the README block, and every block is only parsed with
``ast.parse``.
"""

from __future__ import annotations

import ast
import importlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
BLOCKS = re.findall(r"```python\n(.*?)```", README, flags=re.S)

# A literal copy of the README's Free-key quickstart.
QUICKSTART = '''from openai_agents_flashalpha import FlashAlphaTools

print(FlashAlphaTools().key_levels("AAPL"))
'''

TRACING_OFF = '''from agents import set_tracing_disabled

set_tracing_disabled(True)
'''


def test_readme_has_examples():
    assert len(BLOCKS) >= 5
    assert BLOCKS[0] == QUICKSTART
    assert len(QUICKSTART.strip().splitlines()) < 15


def test_quickstart_copy_runs_offline(fake, capsys, monkeypatch):
    # The literal copy, run as plain code against the offline fake client.
    from .fakes import TEST_KEY

    monkeypatch.setenv("FLASHALPHA_API_KEY", TEST_KEY)
    from openai_agents_flashalpha import FlashAlphaTools

    print(FlashAlphaTools().key_levels("AAPL"))
    printed = capsys.readouterr().out
    assert "'levels'" in printed and "'call_wall': 110.0" in printed


def test_tracing_section_follows_quickstart():
    quick = README.index("## Quickstart (Free key)")
    tracing = README.index("## Tracing and your API key")
    agent = README.index("## Use the tools in an agent")
    assert quick < tracing < agent
    section = README[tracing:agent]
    assert TRACING_OFF in BLOCKS
    assert TRACING_OFF in section
    assert "exported to OpenAI" in section
    assert "key-free text inside its own client" in section


@pytest.mark.parametrize("index", range(len(BLOCKS)))
def test_block_parses_and_imports_exist(index):
    tree = ast.parse(BLOCKS[index])
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            module = importlib.import_module(node.module)
            for alias in node.names:
                assert hasattr(module, alias.name), f"{node.module}.{alias.name}"


def test_readme_first_paragraph_search_words():
    first = README.split("\n\n")[2]
    for words in ("OpenAI Agents SDK", "gamma exposure (GEX)", "dealer positioning", "Black-Scholes Greeks",
                  "implied volatility"):
        assert words in first


def test_package_metadata():
    tomllib = pytest.importorskip("tomllib")  # Python 3.11+

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["version"] == "0.1.2"
    keywords = {k.lower() for k in project["keywords"]}
    for word in ("openai agents sdk", "function tools", "gamma exposure", "gex", "options greeks",
                 "dealer positioning", "openai-agents"):
        assert word in keywords, word
    for word in ("gamma exposure", "GEX", "Greeks", "dealer positioning", "OpenAI Agents SDK"):
        assert word in project["description"], word
    urls = project["urls"]
    assert urls["Homepage"] == "https://flashalpha.com"
    assert urls["Documentation"] == "https://flashalpha.com/docs"
    assert urls["Repository"] == "https://github.com/FlashAlpha-lab/openai-agents-flashalpha"


def test_no_em_dash_in_docs():
    em_dash = chr(0x2014)
    for name in ("README.md", "CHANGELOG.md", "llms.txt"):
        assert em_dash not in (ROOT / name).read_text(encoding="utf-8"), name
