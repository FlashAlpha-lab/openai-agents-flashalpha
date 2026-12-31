"""The README's Python examples compile and import only names that exist."""

from __future__ import annotations

import ast
import importlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
BLOCKS = re.findall(r"```python\n(.*?)```", README, flags=re.S)


def test_readme_has_examples():
    assert len(BLOCKS) >= 4
    assert 'print(FlashAlphaTools().key_levels("AAPL"))' in BLOCKS[0]
    assert len(BLOCKS[0].strip().splitlines()) < 15


@pytest.mark.parametrize("index", range(len(BLOCKS)))
def test_block_compiles_and_imports_exist(index):
    tree = ast.parse(BLOCKS[index])
    compile(tree, f"README block {index}", "exec")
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


def test_no_em_dash_in_docs():
    em_dash = chr(0x2014)
    for name in ("README.md", "CHANGELOG.md", "llms.txt"):
        assert em_dash not in (ROOT / name).read_text(encoding="utf-8"), name
