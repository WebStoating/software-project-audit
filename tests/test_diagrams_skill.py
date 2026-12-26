"""The architecture-diagrams skill: packaging rules (AGENTS.md hard rules)."""
import ast
import json
import re
import sys

import pytest

from helpers import FORBIDDEN_TOOL_NAMES, PLUGIN_DIR

C4_DIR = PLUGIN_DIR / "skills" / "architecture-diagrams"


def _text():
    return (C4_DIR / "SKILL.md").read_text(encoding="utf-8")


def _frontmatter(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert m
    data = {}
    for line in m.group(1).splitlines():
        if line and not line.startswith((" ", "\t")) and ":" in line:
            k, v = line.split(":", 1)
            data[k.strip()] = v.strip().strip('"')
    version = re.search(r'^\s+version:\s*"?([^"\n]+)"?', m.group(1), re.M)
    data["version"] = version.group(1) if version else None
    return data


def test_frontmatter_and_limits():
    fm = _frontmatter(_text())
    assert fm["name"] == C4_DIR.name == "architecture-diagrams"
    assert 0 < len(fm["description"]) <= 1024
    assert 0 < len(fm["compatibility"]) <= 500
    assert len(_text().splitlines()) < 500


def test_version_matches_plugin():
    version = _frontmatter(_text())["version"]
    for manifest in (PLUGIN_DIR / "plugin.json", PLUGIN_DIR / ".claude-plugin" / "plugin.json"):
        assert json.loads(manifest.read_text(encoding="utf-8"))["version"] == version


def test_no_agent_specific_tool_names():
    for f in [C4_DIR / "SKILL.md"] + sorted((C4_DIR / "references").glob("*.md")):
        text = f.read_text(encoding="utf-8")
        for bad in FORBIDDEN_TOOL_NAMES:
            assert bad not in text, "%s in %s" % (bad, f)


def test_skill_md_links_and_reference_index_resolve():
    text = _text()
    for rel in re.findall(r"`((?:references|assets|scripts)/[^`*]+?)`", text):
        assert (C4_DIR / rel).exists(), rel
    for folder in ("references", "assets"):
        for f in (C4_DIR / folder).iterdir():
            assert "%s/%s" % (folder, f.name) in text, f.name


def test_skill_md_mentions_every_subcommand():
    import diagrams as c4

    for name in c4.SUBCOMMANDS:
        assert "diagrams.py %s" % name in _text(), name


def test_skill_md_asks_for_the_area():
    text = _text()
    assert "ask the user which area" in text
    assert "--level context" in text


def test_scripts_are_stdlib_only_without_shell_or_match():
    stdlib = set(getattr(sys, "stdlib_module_names", ())) or None
    for f in [C4_DIR / "scripts" / "diagrams.py"] + sorted((C4_DIR / "scripts" / "diagramslib").glob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            assert type(node).__name__ != "Match", f
            if isinstance(node, ast.keyword) and node.arg == "shell":
                pytest.fail("shell= in %s" % f)
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module]
            for n in names:
                top = n.split(".")[0]
                assert top in ("diagramslib", "__future__") or stdlib is None or top in stdlib, "%s imports %s" % (f, n)


def test_c4_guide_covers_dotnet():
    text = (C4_DIR / "references" / "c4-diagrams.md").read_text(encoding="utf-8")
    for level, nxt in (("- **Container:**", "- **Component:**"), ("- **Component:**", "- **Code:**"),
                       ("- **Code:**", "- **Relationships:**")):
        block = text.split(level, 1)[1].split(nxt, 1)[0]
        assert ".NET" in block, level
    assert "ASP.NET Core" in text
    assert ".NET" in _frontmatter(_text())["description"]


def test_c4_guide_covers_jvm():
    text = (C4_DIR / "references" / "c4-diagrams.md").read_text(encoding="utf-8")
    for level, nxt in (("- **Container:**", "- **Component:**"), ("- **Component:**", "- **Code:**"),
                       ("- **Code:**", "- **Relationships:**")):
        block = text.split(level, 1)[1].split(nxt, 1)[0]
        assert "Java" in block, level
    assert "Spring Boot" in text
    assert "Java" in _frontmatter(_text())["description"]


def test_skill_md_offers_data_level():
    text = _text()
    assert "--level data" in text and "references/data-diagrams.md" in text
    desc = _frontmatter(text)["description"]
    assert "ER diagram" in desc and "data dictionary" in desc


def test_data_reference_covers_every_stack_and_store_kind():
    from diagramslib.datamodel import STORE_KINDS

    ref = (C4_DIR / "references" / "data-diagrams.md").read_text(encoding="utf-8")
    for label in ("**Python:**", "**JS/TS:**", "**.NET:**", "**Java/Kotlin:**") + STORE_KINDS:
        assert label in ref, label


def test_data_reference_example_model_is_valid(tmp_path):
    import json as _json
    from diagramslib.datamodel import validate_data_model

    ref = (C4_DIR / "references" / "data-diagrams.md").read_text(encoding="utf-8")
    model = _json.loads(re.search(r"```json\n(.*?)\n```", ref, re.S).group(1))
    for e in [s for s in model["stores"]] + model["entities"] + model["relationships"]:
        for ev in e["evidence"]:
            path = tmp_path / ev.split(":")[0]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n", encoding="utf-8")
    assert validate_data_model(model, tmp_path, None) == []
