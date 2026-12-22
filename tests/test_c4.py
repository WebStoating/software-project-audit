import copy
from pathlib import Path

import pytest

from auditlib import c4


@pytest.fixture
def project(tmp_path):
    p = tmp_path / "project"
    (p / "src").mkdir(parents=True)
    (p / "src" / "app.py").write_text("print('hi')\n" * 10, encoding="utf-8")
    (p / "audit").mkdir()
    (p / "audit" / "FINDINGS.json").write_text("[]\n", encoding="utf-8")
    return p


def model(level="context", scope=None, **over):
    m = {
        "level": level,
        "scope": scope,
        "title": "Shop",
        "elements": [
            {"id": "user", "kind": "person", "name": "Customer", "evidence": [], "inferred": True},
            {"id": "shop", "kind": "system", "name": "Shop", "evidence": ["src/app.py"], "inferred": False},
        ],
        "relationships": [
            {"from": "user", "to": "shop", "label": "buys", "evidence": ["src/app.py:1"], "inferred": False},
        ],
    }
    m.update(over)
    return m


def errs(m, project, level=None, scope=None):
    return c4.validate_model(m, project, level or m.get("level"), scope if scope is not None else m.get("scope"))


def test_valid_context_model_has_no_errors(project):
    assert errs(model(), project) == []


def test_context_rejects_scope(project):
    m = model(scope="api")
    assert any("scope" in e for e in c4.validate_model(m, project, "context", None))


def test_level_mismatch(project):
    assert any("level" in e for e in c4.validate_model(model(), project, "container", "api"))


def test_duplicate_id(project):
    m = model()
    m["elements"].append(copy.deepcopy(m["elements"][1]))
    assert any("duplicate" in e and "shop" in e for e in errs(m, project))


def test_kind_not_allowed_for_level(project):
    m = model()
    m["elements"][1]["kind"] = "component"
    assert any("shop" in e and "component" in e for e in errs(m, project))


def test_component_level_allows_person_and_external_system(project):
    m = model(level="component", scope="api")
    m["elements"].append({"id": "pay", "kind": "system", "name": "Stripe", "external": True,
                          "evidence": [], "inferred": True})
    m["elements"].append({"id": "api", "kind": "container", "name": "API", "evidence": ["src/app.py"],
                          "inferred": False})
    m["elements"].append({"id": "auth", "kind": "component", "name": "Auth", "parent": "api",
                          "evidence": ["src/app.py"], "inferred": False})
    assert errs(m, project) == []


def test_dangling_relationship(project):
    m = model()
    m["relationships"][0]["to"] = "ghost"
    assert any("ghost" in e for e in errs(m, project))


def test_parent_must_be_system_or_container(project):
    m = model()
    m["elements"][1]["parent"] = "user"
    assert any("parent" in e for e in errs(m, project))


def test_parent_must_exist(project):
    m = model()
    m["elements"][1]["parent"] = "ghost"
    assert any("parent" in e and "ghost" in e for e in errs(m, project))


def test_parent_cycle(project):
    m = model(level="container", scope="shop")
    m["elements"].append({"id": "a", "kind": "system", "name": "A", "parent": "b", "evidence": [], "inferred": True})
    m["elements"].append({"id": "b", "kind": "system", "name": "B", "parent": "a", "evidence": [], "inferred": True})
    assert any("cycle" in e for e in errs(m, project))


def test_non_inferred_needs_evidence(project):
    m = model()
    m["elements"][1]["evidence"] = []
    assert any("shop" in e and "evidence" in e for e in errs(m, project))


def test_non_inferred_relationship_needs_evidence(project):
    m = model()
    m["relationships"][0]["evidence"] = []
    assert any("user->shop" in e and "evidence" in e for e in errs(m, project))


def test_inferred_without_evidence_ok(project):
    m = model()
    m["elements"][1].update(evidence=[], inferred=True)
    assert errs(m, project) == []


def test_evidence_path_missing(project):
    m = model()
    m["elements"][1]["evidence"] = ["src/missing.py"]
    assert any("src/missing.py" in e for e in errs(m, project))


def test_evidence_line_suffix_accepted(project):
    m = model()
    m["elements"][1]["evidence"] = ["src/app.py:3-9"]
    assert errs(m, project) == []


@pytest.mark.parametrize("bad", ["../x.py", "/etc/passwd", "audit/FINDINGS.json", "src/app.py:x"])
def test_evidence_path_rejected(project, bad):
    (project.parent / "x.py").write_text("", encoding="utf-8")
    m = model()
    m["elements"][1]["evidence"] = [bad]
    assert any(bad in e for e in errs(m, project))


def test_schema_error_for_bad_id(project):
    m = model()
    m["elements"][1]["id"] = "1bad"
    assert any("pattern" in e for e in errs(m, project))


def test_non_object_model(project):
    assert c4.validate_model([], project, "context", None) != []
