import copy
from pathlib import Path

import pytest

from diagramslib import model as c4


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


def test_deeper_level_needs_scope(project):
    m = model(level="container", scope=None)
    assert any("scope" in e for e in c4.validate_model(m, project, "container", None))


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


# --- rendering -------------------------------------------------------------------------------------

def test_slugify():
    assert c4.slugify("API Service") == "api-service"
    assert c4.slugify("src/billing/") == "src-billing"
    assert c4.slugify("!!!") == ""
    assert c4.slugify("  ") == ""


def test_diagram_name():
    assert c4.diagram_name("context", None) == "context"
    assert c4.diagram_name("component", "API Service") == "component-api-service"


def context_model():
    return {
        "level": "context", "scope": None, "title": "Shop",
        "elements": [
            {"id": "user", "kind": "person", "name": "Customer", "description": "Buys things",
             "evidence": [], "inferred": True},
            {"id": "shop", "kind": "system", "name": "Shop", "evidence": ["src/app.py"], "inferred": False},
            {"id": "pay", "kind": "system", "name": "Stripe", "description": "Payments", "external": True,
             "evidence": ["src/app.py:4"], "inferred": False},
        ],
        "relationships": [
            {"from": "user", "to": "shop", "label": "buys", "evidence": [], "inferred": True},
            {"from": "shop", "to": "pay", "label": "charges", "technology": "HTTPS",
             "evidence": ["src/app.py:4"], "inferred": False},
        ],
    }


def test_context_mermaid():
    assert c4.to_mermaid(context_model()) == "\n".join([
        "C4Context",
        "  title Shop",
        '  Person(user, "Customer (inferred)", "Buys things")',
        '  System(shop, "Shop", "")',
        '  System_Ext(pay, "Stripe", "Payments")',
        '  Rel(user, shop, "buys (inferred)")',
        '  Rel(shop, pay, "charges", "HTTPS")',
    ])


def test_container_boundary_nests_children():
    m = {
        "level": "container", "scope": "app", "title": "App",
        "elements": [
            {"id": "app", "kind": "system", "name": "App", "evidence": ["src/app.py"], "inferred": False},
            {"id": "api", "kind": "container", "name": "API", "technology": "FastAPI", "description": "REST",
             "parent": "app", "evidence": ["src/app.py"], "inferred": False},
            {"id": "db", "kind": "container_db", "name": "DB", "technology": "Postgres", "parent": "app",
             "evidence": ["src/app.py"], "inferred": False},
        ],
        "relationships": [],
    }
    assert c4.to_mermaid(m) == "\n".join([
        "C4Container",
        "  title App",
        '  System_Boundary(app, "App") {',
        '    Container(api, "API", "FastAPI", "REST")',
        '    ContainerDb(db, "DB", "Postgres", "")',
        "  }",
    ])


def test_inferred_marked():
    m = context_model()
    m["elements"][1]["inferred"] = True
    assert 'System(shop, "Shop (inferred)", "")' in c4.to_mermaid(m)


def test_code_level_class_diagram():
    m = {
        "level": "code", "scope": "src/auth", "title": "Auth: internals",
        "elements": [
            {"id": "auth", "kind": "module", "name": "Auth", "evidence": ["src/app.py"], "inferred": False},
            {"id": "db", "kind": "class", "name": "Db", "evidence": ["src/app.py"], "inferred": False},
        ],
        "relationships": [{"from": "auth", "to": "db", "label": "reads", "evidence": [], "inferred": False}],
    }
    assert c4.to_mermaid(m) == "\n".join([
        "---",
        'title: "Auth: internals"',
        "---",
        "classDiagram",
        '  class n_auth["Auth"]',
        "  <<module>> n_auth",
        '  class n_db["Db"]',
        "  n_auth --> n_db : reads",
    ])


def test_text_sanitised():
    m = context_model()
    m["elements"][1]["name"] = 'a"b\n{c}<d>`e'
    assert 'System(shop, "a\'b cde", "")' in c4.to_mermaid(m)


def test_render_file_layout():
    text = c4.render_file(context_model())
    assert text.startswith("# Shop\n\nLevel: System Context. Scope: whole system. "
                           "Elements marked (inferred) were not confirmed in code.\n\n```mermaid\nC4Context\n")
    assert "\n```\n\n## Evidence\n\n| Element | Kind | Evidence |" in text
    assert "| Stripe | system (external) | src/app.py:4 |" in text
    assert "| Customer | person | inferred |" in text
    assert "| Relationship | Evidence |" in text
    assert "| Shop → Stripe: charges | src/app.py:4 |" in text
    assert text.endswith("\n")


def test_render_file_scope_line_for_deeper_levels():
    m = context_model()
    m.update(level="container", scope="Shop")
    assert "Level: Container. Scope: Shop." in c4.render_file(m)


def test_render_file_is_deterministic():
    assert c4.render_file(context_model()) == c4.render_file(context_model())


# --- c4 subcommand -----------------------------------------------------------------------------------

import json  # noqa: E402

import diagrams as cli  # noqa: E402
from diagramslib import files as c4files  # noqa: E402


def write_model(project, name, m):
    p = project / "audit" / "diagrams" / "model" / (name + ".json")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(m), encoding="utf-8")
    return p


def files(project):
    return sorted(str(p.relative_to(project)) for p in project.rglob("*") if p.is_file())


def test_c4_context_writes_diagram(project, capsys):
    write_model(project, "context", context_model())
    before = [f for f in files(project) if not f.startswith("audit/diagrams/")]
    assert cli.main(["draw", "--project", str(project), "--level", "context"]) == 0
    out = project / "audit" / "diagrams" / "c4-context.md"
    assert out.read_text(encoding="utf-8") == c4.render_file(context_model())
    assert [f for f in files(project) if not f.startswith("audit/diagrams/")] == before
    assert "Wrote" in capsys.readouterr().out


def test_c4_context_rejects_scope(project, capsys):
    assert cli.main(["draw", "--project", str(project), "--level", "context", "--scope", "x"]) == 2


def test_c4_container_requires_scope(project, capsys):
    assert cli.main(["draw", "--project", str(project), "--level", "container"]) == 2
    assert "--scope" in capsys.readouterr().err


def test_draw_needs_level(project, capsys):
    assert cli.main(["draw", "--project", str(project)]) == 2


def test_c4_scope_without_alnum(project, capsys):
    assert cli.main(["draw", "--project", str(project), "--level", "component", "--scope", "!!!"]) == 2
    assert "letter or digit" in capsys.readouterr().err
    assert not (project / "audit" / "diagrams").exists()


def test_c4_missing_model_names_expected_path(project, capsys):
    assert cli.main(["draw", "--project", str(project), "--level", "container", "--scope", "API"]) == 2
    assert "diagrams/model/container-api.json" in capsys.readouterr().err


def test_c4_invalid_json(project, capsys):
    p = write_model(project, "context", {})
    p.write_text("{not json", encoding="utf-8")
    assert cli.main(["draw", "--project", str(project), "--level", "context"]) == 2


def test_c4_invalid_model_writes_nothing(project, capsys):
    m = context_model()
    m["relationships"][0]["to"] = "ghost"
    write_model(project, "context", m)
    assert cli.main(["draw", "--project", str(project), "--level", "context"]) == 1
    assert "ghost" in capsys.readouterr().out
    assert not (project / "audit" / "diagrams" / "c4-context.md").exists()


def test_c4_redraw_overwrites_identically(project, capsys):
    write_model(project, "context", context_model())
    args = ["draw", "--project", str(project), "--level", "context"]
    assert cli.main(args) == 0
    first = (project / "audit" / "diagrams" / "c4-context.md").read_bytes()
    assert cli.main(args) == 0
    assert (project / "audit" / "diagrams" / "c4-context.md").read_bytes() == first


def test_c4_refuses_symlinked_diagrams_dir(project, tmp_path, capsys):
    outside = tmp_path / "outside"
    (outside / "model").mkdir(parents=True)
    (outside / "model" / "context.json").write_text(json.dumps(context_model()), encoding="utf-8")
    (project / "audit" / "diagrams").symlink_to(outside, target_is_directory=True)
    assert cli.main(["draw", "--project", str(project), "--level", "context"]) == 2
    assert sorted(p.name for p in outside.iterdir()) == ["model"]


def test_c4_refuses_symlinked_target(project, tmp_path, capsys):
    write_model(project, "context", context_model())
    victim = tmp_path / "victim.md"
    victim.write_text("keep", encoding="utf-8")
    (project / "audit" / "diagrams" / "c4-context.md").symlink_to(victim)
    assert cli.main(["draw", "--project", str(project), "--level", "context"]) == 2
    assert victim.read_text(encoding="utf-8") == "keep"


def test_c4_list(project, capsys):
    write_model(project, "context", context_model())
    assert cli.main(["draw", "--project", str(project), "--level", "context"]) == 0
    m = context_model()
    m.update(level="component", scope="API")
    write_model(project, "component-api", m)
    capsys.readouterr()
    assert cli.main(["list", "--project", str(project)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "component-api\tcomponent\tAPI\tnot drawn" in out
    assert "context\tcontext\t-\tdrawn" in out


# --- Mermaid validity (final review) ---------------------------------------------------------------

def test_relationship_to_a_boundary_rejected(project):
    m = model(level="container", scope="Shop")
    m["elements"].append({"id": "api", "kind": "container", "name": "API", "parent": "shop",
                          "evidence": ["src/app.py"], "inferred": False})
    errs_ = errs(m, project)
    assert any("user->shop" in e and "boundary" in e for e in errs_)


def test_c4_title_drops_semicolon_and_hash():
    m = context_model()
    m["title"] = "Billing (C#); workers"
    assert "  title Billing (C) workers" in c4.to_mermaid(m).splitlines()


def _code_model(**over):
    m = {
        "level": "code", "scope": "src", "title": "T",
        "elements": [
            {"id": "note", "kind": "module", "name": "Note", "evidence": [], "inferred": True},
            {"id": "style", "kind": "class", "name": "Style", "evidence": [], "inferred": True},
        ],
        "relationships": [{"from": "note", "to": "style", "label": "calls: x; y", "evidence": [], "inferred": True}],
    }
    m.update(over)
    return m


def test_code_level_ids_are_prefixed_so_keywords_are_safe():
    out = c4.to_mermaid(_code_model()).splitlines()
    assert '  class n_note["Note (inferred)"]' in out
    assert "  <<module>> n_note" in out
    assert "  n_note --> n_style : calls x y (inferred)" in out


def test_code_level_title_is_json_quoted():
    out = c4.to_mermaid(_code_model(title='src\\auth "x"')).splitlines()
    assert out[1] == 'title: "src\\\\auth \'x\'"'


# --- check (moved from the audit's validate) ----------------------------------------------------------

def _c4_model():
    return {
        "level": "context", "scope": None, "title": "App",
        "elements": [{"id": "app", "kind": "system", "name": "App", "evidence": ["src/app.py"], "inferred": False}],
        "relationships": [],
    }


def _draw(project, name="context", m=None):
    m = m or _c4_model()
    src = c4files.model_path(project, name)
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(json.dumps(m), encoding="utf-8")
    c4files.diagram_path(project, name).write_text(c4.render_file(m), encoding="utf-8")
    return src


def test_check_without_diagrams_is_ok(project, capsys):
    assert cli.main(["check", "--project", str(project)]) == 0
    assert capsys.readouterr().out.strip() == "OK"


def test_list_without_models_says_so(project, capsys):
    assert cli.main(["list", "--project", str(project)]) == 0
    assert "No diagram models" in capsys.readouterr().out


def test_check_valid_diagram_passes(project, capsys):
    _draw(project)
    assert c4files.check_diagrams(project) == []
    assert cli.main(["check", "--project", str(project)]) == 0


def test_check_stale_diagram_reported(project, capsys):
    src = _draw(project)
    m = json.loads(src.read_text(encoding="utf-8"))
    m["title"] = "Renamed"
    src.write_text(json.dumps(m), encoding="utf-8")
    errs = c4files.check_diagrams(project)
    assert len(errs) == 1 and "c4-context.md" in errs[0] and "stale" in errs[0]
    assert cli.main(["check", "--project", str(project)]) == 1


def test_check_missing_diagram_for_model_reported(project):
    _draw(project)
    c4files.diagram_path(project, "context").unlink()
    assert any("c4-context.md" in e for e in c4files.check_diagrams(project))


def test_check_orphan_diagram_reported(project):
    _draw(project)
    c4files.diagram_path(project, "container-x").write_text("# x\n", encoding="utf-8")
    errs = c4files.check_diagrams(project)
    assert len(errs) == 1 and "c4-container-x.md" in errs[0] and "no model" in errs[0]


def test_check_invalid_model_reported(project):
    m = _c4_model()
    m["elements"][0]["evidence"] = ["src/missing.py"]
    _draw(project, m=m)
    assert any("src/missing.py" in e for e in c4files.check_diagrams(project))


def test_check_model_file_name_must_match_level_and_scope(project):
    _draw(project, name="container-api")
    assert any("container-api.json" in e and "context" in e for e in c4files.check_diagrams(project))


def test_check_unreadable_model_reported(project):
    src = _draw(project)
    src.write_text("{nope", encoding="utf-8")
    assert any("context.json" in e for e in c4files.check_diagrams(project))


def test_messages_name_diagrams_py(project):
    write_model(project, "context", context_model())
    assert any("run diagrams.py draw" in e for e in c4files.check_diagrams(project))
    assert cli.build_parser().prog == "diagrams.py"


# --- data level ------------------------------------------------------------------------------------

from data_fixtures import data_model  # noqa: E402
from diagramslib import datamodel  # noqa: E402


def one_store_model():
    m = data_model(scope="Shop DB")
    m["stores"], m["entities"], m["relationships"] = m["stores"][:1], m["entities"][:2], m["relationships"][:1]
    return m


def test_data_draw_all_stores(project, capsys):
    write_model(project, "data", data_model())
    before = [f for f in files(project) if not f.startswith("audit/diagrams/")]
    assert cli.main(["draw", "--project", str(project), "--level", "data"]) == 0
    out = project / "audit" / "diagrams" / "data.md"
    assert out.read_text(encoding="utf-8") == datamodel.render_data_file(data_model())
    assert [f for f in files(project) if not f.startswith("audit/diagrams/")] == before


def test_data_draw_one_store(project):
    write_model(project, "data-shop-db", one_store_model())
    assert cli.main(["draw", "--project", str(project), "--level", "data", "--scope", "Shop DB"]) == 0
    assert (project / "audit" / "diagrams" / "data-shop-db.md").is_file()


def test_data_scope_without_alnum(project, capsys):
    assert cli.main(["draw", "--project", str(project), "--level", "data", "--scope", "!!!"]) == 2
    assert "letter or digit" in capsys.readouterr().err


def test_data_missing_model_names_expected_path(project, capsys):
    assert cli.main(["draw", "--project", str(project), "--level", "data"]) == 2
    assert "diagrams/model/data.json" in capsys.readouterr().err


def test_data_invalid_model_writes_nothing(project, capsys):
    write_model(project, "data", data_model(stores=[]))
    assert cli.main(["draw", "--project", str(project), "--level", "data"]) == 1
    assert not (project / "audit" / "diagrams" / "data.md").exists()


def test_check_data_diagram_ok_stale_missing_orphan(project):
    write_model(project, "data", data_model())
    assert cli.main(["draw", "--project", str(project), "--level", "data"]) == 0
    assert c4files.check_diagrams(project) == []
    out = project / "audit" / "diagrams" / "data.md"
    out.write_text(out.read_text(encoding="utf-8") + "edit\n", encoding="utf-8")
    assert any("stale or was edited" in e for e in c4files.check_diagrams(project))
    out.unlink()
    assert any("is missing; run diagrams.py draw" in e for e in c4files.check_diagrams(project))
    (project / "audit" / "diagrams" / "data-x.md").write_text("x\n", encoding="utf-8")
    assert any("data-x.md has no model" in e for e in c4files.check_diagrams(project))


def test_check_mixed_c4_and_data(project, capsys):
    write_model(project, "context", context_model())
    write_model(project, "data", data_model())
    assert cli.main(["draw", "--project", str(project), "--level", "context"]) == 0
    assert cli.main(["draw", "--project", str(project), "--level", "data"]) == 0
    capsys.readouterr()
    assert cli.main(["check", "--project", str(project)]) == 0
    assert capsys.readouterr().out.strip() == "OK"


def test_list_shows_data_model(project, capsys):
    write_model(project, "data", data_model())
    cli.main(["draw", "--project", str(project), "--level", "data"])
    capsys.readouterr()
    cli.main(["list", "--project", str(project)])
    assert "data\tdata\t-\tdrawn" in capsys.readouterr().out.splitlines()
