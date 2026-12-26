from data_fixtures import data_model, entity
from diagramslib import datamodel
from test_data_model import with_reviews


def rel(a, b, fc="exactly_one", tc="zero_or_many", label="x"):
    return {"from": a, "to": b, "from_cardinality": fc, "to_cardinality": tc, "label": label,
            "evidence": [], "inferred": False}


def two_tables(*rels):
    return {"level": "data", "scope": None, "title": "T",
            "stores": [{"id": "s", "name": "S", "kind": "relational", "evidence": [], "inferred": True}],
            "entities": [{"id": i, "store": "s", "name": i.upper(), "fields": [], "evidence": [], "inferred": False}
                         for i in ("a", "b")],
            "relationships": list(rels)}


def in_order(text, parts):
    pos = 0
    for p in parts:
        i = text.find(p, pos)
        assert i >= 0, "missing or out of order: %r" % p
        pos = i + len(p)


def test_relational_store_er_diagram():
    assert datamodel.store_mermaid(data_model(), "sql") == "\n".join([
        "erDiagram",
        '  e_customers["Customers"] {',
        "    int Id PK",
        '    nvarchar(256) Email UK "Login email"',
        "  }",
        '  e_orders["Orders"] {',
        "    int Id PK",
        "    int CustomerId FK",
        '    decimal(18_2) Total "Order total"',
        "  }",
        '  e_customers ||--o{ e_orders : "places"',
    ])


def test_cardinality_markers():
    froms = dict(zip(datamodel.CARDINALITIES, ["||", "|o", "}o", "}|"]))
    tos = dict(zip(datamodel.CARDINALITIES, ["||", "o|", "o{", "|{"]))
    for fc, fm in froms.items():
        for tc, tm in tos.items():
            out = datamodel.store_mermaid(two_tables(rel("a", "b", fc, tc)), "s")
            assert out.splitlines()[-1] == '  e_a %s--%s e_b : "x"' % (fm, tm)


def test_entity_without_fields_has_no_block():
    assert datamodel.store_mermaid(two_tables(), "s") == "\n".join(["erDiagram", '  e_a["A"]', '  e_b["B"]'])


def test_graph_store_flowchart():
    assert datamodel.store_mermaid(data_model(), "graph") == "\n".join([
        "flowchart LR",
        '  n_person["Person"]',
        '  n_person -->|"FOLLOWS (inferred)"| n_person',
    ])


def test_graph_two_relationship_types_between_same_labels():
    m = data_model()
    m["relationships"].append(rel("person", "person", "zero_or_many", "zero_or_many", "BLOCKS"))
    out = datamodel.store_mermaid(m, "graph")
    assert '  n_person -->|"FOLLOWS (inferred)"| n_person' in out
    assert '  n_person -->|"BLOCKS"| n_person' in out


def test_key_value_store_has_no_diagram():
    assert datamodel.store_mermaid(data_model(), "cache") is None


def test_store_without_entities_has_no_diagram():
    m = data_model()
    m["stores"].append({"id": "empty", "name": "Archive", "kind": "relational", "evidence": [], "inferred": True})
    assert datamodel.store_mermaid(m, "empty") is None
    out = datamodel.render_data_file(m)
    in_order(out, ["## Archive (inferred) (relational)", "No entities found in code.", "## Evidence"])


def test_awkward_names_and_types():
    m = two_tables()
    m["entities"][0].update(id="end", name="Order Line [v2]", fields=[
        {"name": "2fa code", "type": "Map<String, Object>"},
        {"name": "tags", "type": "string[]"},
        {"name": "n", "type": "123abc"},
    ])
    out = datamodel.store_mermaid(m, "s")
    assert '  e_end["Order Line v2"] {' in out
    assert "    Map_String_Object_ _2fa_code" in out
    assert "    string[] tags" in out
    assert "    t123abc n" in out
    assert "| 2fa code | Map\\<String, Object\\> |" in datamodel.render_data_file(m)


def test_text_in_mermaid_and_tables():
    m = data_model()
    entity(m, "orders")["fields"][2]["description"] = 'say "hi" | a\nb'
    assert '    decimal(18_2) Total "say \'hi\' | a b"' in datamodel.store_mermaid(m, "sql")
    assert '| say "hi" \\| a<br>b |' in datamodel.render_data_file(m)


def test_inferred_entity_marked():
    m = data_model()
    entity(m, "orders")["inferred"] = True
    assert '  e_orders["Orders (inferred)"] {' in datamodel.store_mermaid(m, "sql")


def test_render_data_file_layout():
    out = datamodel.render_data_file(data_model())
    in_order(out, [
        "# Shop: data stores",
        "Level: Data. Scope: all stores. Items marked (inferred) were not confirmed in code.",
        "## Stores",
        "| Store | Kind | Technology | Evidence |",
        "## Shop DB (relational, SQL Server (EF Core))",
        "```mermaid\nerDiagram",
        "### Customers",
        "| Field | Type | Key | Nullable | Default | Description | Evidence |",
        "| Email | nvarchar(256) | UK | no |  | Login email |  |",
        "## Cache (key_value, Redis)",
        "| Key pattern | Type | TTL | Description | Evidence |",
        "| cart:{userId} | hash | 7d |  | src/app.py:5 |",
        "## Graph (inferred) (graph, Neo4j)",
        "| Relationship | From | To | Properties | Evidence |",
        "| FOLLOWS | Person | Person | since: date | inferred |",
        "## Evidence",
    ])
    assert "## Cross-store references" not in out


def test_render_scope_line_for_one_store():
    m = data_model(scope="Shop DB")
    m["stores"] = m["stores"][:1]
    m["entities"] = m["entities"][:2]
    m["relationships"] = m["relationships"][:1]
    assert "Level: Data. Scope: Shop DB. Items marked" in datamodel.render_data_file(m)


def test_ttl_none_shown():
    m = data_model()
    entity(m, "cart")["ttl"] = None
    assert "| cart:{userId} | hash | none |" in datamodel.render_data_file(m)


def test_key_value_fields_table():
    m = data_model()
    entity(m, "cart")["fields"] = [{"name": "items", "type": "string"}]
    in_order(datamodel.render_data_file(m), ["## Cache", "### cart:{userId}", "| items | string |"])


def test_cross_store_references_table():
    m = with_reviews(data_model())
    out = datamodel.render_data_file(m)
    in_order(out, ["## Cross-store references", "| From | To | Label | Evidence |",
                   "| Reviews (Reviews DB) | Customers (Shop DB) | written by | src/app.py:9 |"])
    assert "e_reviews" not in datamodel.store_mermaid(m, "sql")
    assert "e_customers" not in datamodel.store_mermaid(m, "docs")


def test_render_data_file_is_deterministic():
    a, b = datamodel.render_data_file(data_model()), datamodel.render_data_file(data_model())
    assert a == b and a.endswith("\n")


def test_markdown_special_characters_are_escaped():
    m = data_model()
    entity(m, "orders")["fields"].append({"name": "Items", "type": "ICollection<OrderItem>",
                                          "description": "line one\n## not a heading"})
    entity(m, "cart")["name"] = "cart:*:item:*"
    entity(m, "cart")["fields"] = [{"name": "qty", "type": "int"}]
    out = datamodel.render_data_file(m)
    assert "| Items | ICollection\\<OrderItem\\> |" in out
    assert "| cart:\\*:item:\\* | hash |" in out
    assert "### cart:\\*:item:\\*" in out
    assert "\n## not a heading" not in out


def test_ttl_absent_is_unknown_not_none():
    m = data_model()
    del entity(m, "cart")["ttl"]
    assert "| cart:{userId} | hash | unknown |" in datamodel.render_data_file(m)
