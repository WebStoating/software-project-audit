import pytest

from data_fixtures import data_model, entity
from diagramslib import datamodel


@pytest.fixture
def project(tmp_path):
    p = tmp_path / "project"
    (p / "src").mkdir(parents=True)
    (p / "src" / "app.py").write_text("x = 1\n" * 10, encoding="utf-8")
    (p / "audit").mkdir()
    (p / "audit" / "FINDINGS.json").write_text("[]\n", encoding="utf-8")
    return p


def errs(m, project, scope=None):
    return datamodel.validate_data_model(m, project, scope)


def has(errors, text):
    assert any(text in e for e in errors), errors


def test_valid_data_model_has_no_errors(project):
    assert errs(data_model(), project) == []


def test_level_must_be_data(project):
    e = errs(data_model(level="context"), project)
    assert e and all(x.startswith("model: ") for x in e)


def test_scope_must_be_null_without_scope(project):
    has(errs(data_model(scope="sql"), project), "scope must be null")


def test_scope_mismatch(project):
    m = data_model(scope="Shop DB")
    m["stores"] = m["stores"][:1]
    has(errs(m, project, "Cache"), "was requested")


def test_scoped_model_needs_exactly_one_store(project):
    has(errs(data_model(scope="Shop DB"), project, "Shop DB"), "exactly one store")


def test_duplicate_id_across_stores_and_entities(project):
    m = data_model()
    entity(m, "orders")["id"] = "sql"
    has(errs(m, project), "sql: duplicate id")


def test_entity_store_must_exist(project):
    m = data_model()
    entity(m, "orders")["store"] = "nope"
    has(errs(m, project), "orders: store nope is not a store")


def test_relationship_end_must_be_entity(project):
    m = data_model()
    m["relationships"][0]["to"] = "sql"
    has(errs(m, project), "rel customers->sql: sql is not an entity")


@pytest.mark.parametrize("attr,value", [("redis_type", "hash"), ("ttl", "1h")])
def test_redis_type_only_for_key_value(project, attr, value):
    m = data_model()
    entity(m, "orders")[attr] = value
    has(errs(m, project), "orders: redis_type and ttl are only for key_value stores")


def test_key_value_entity_takes_no_relationships(project):
    m = data_model()
    m["relationships"].append({"from": "cart", "to": "orders", "from_cardinality": "exactly_one",
                               "to_cardinality": "exactly_one", "label": "holds", "evidence": [],
                               "inferred": True})
    has(errs(m, project), "cart is in a key_value store")


def test_relationship_fields_only_inside_graph(project):
    m = data_model()
    m["relationships"][0]["fields"] = [{"name": "x", "type": "int"}]
    has(errs(m, project), "fields are only for relationships inside one graph store")


def test_embedded_only_inside_document(project):
    m = data_model()
    m["relationships"][0]["embedded"] = True
    has(errs(m, project), "embedded is only for relationships inside one document store")


def with_reviews(m):
    m["stores"].append({"id": "docs", "name": "Reviews DB", "kind": "document", "technology": "MongoDB",
                        "evidence": ["src/app.py:8"], "inferred": False})
    m["entities"].append({"id": "reviews", "store": "docs", "name": "Reviews",
                          "fields": [{"name": "_id", "type": "ObjectId", "keys": ["PK"]}],
                          "evidence": ["src/app.py:8"], "inferred": False})
    m["relationships"].append({"from": "reviews", "to": "customers", "from_cardinality": "zero_or_many",
                               "to_cardinality": "exactly_one", "label": "written by",
                               "evidence": ["src/app.py:9"], "inferred": False})
    return m


def test_cross_store_relationship_is_valid(project):
    assert errs(with_reviews(data_model()), project) == []


def test_duplicate_field_name(project):
    m = data_model()
    entity(m, "orders")["fields"].append({"name": "Id", "type": "int"})
    has(errs(m, project), "orders: duplicate field Id")


@pytest.mark.parametrize("where", ["store", "entity", "relationship"])
def test_non_inferred_needs_evidence(project, where):
    m = data_model()
    item = {"store": m["stores"][0], "entity": entity(m, "orders"), "relationship": m["relationships"][0]}[where]
    item["evidence"] = []
    has(errs(m, project), "no evidence; cite a file or mark it inferred")


@pytest.mark.parametrize("bad,msg", [("../x.py", "points outside the project"),
                                     ("audit/FINDINGS.json", "points into audit/"),
                                     ("src/missing.py", "does not exist")])
def test_evidence_rules_shared(project, bad, msg):
    m = data_model()
    entity(m, "orders")["evidence"] = [bad]
    has(errs(m, project), msg)


def test_field_evidence_checked(project):
    m = data_model()
    entity(m, "orders")["fields"][0]["evidence"] = ["src/missing.py:1"]
    has(errs(m, project), "does not exist")


def test_bad_cardinality(project):
    m = data_model()
    m["relationships"][0]["to_cardinality"] = "many"
    e = errs(m, project)
    assert e and e[0].startswith("model: ")


def test_bad_key(project):
    m = data_model()
    entity(m, "orders")["fields"][0]["keys"] = ["PRIMARY"]
    e = errs(m, project)
    assert e and e[0].startswith("model: ")


def test_non_object_model(project):
    e = errs([], project)
    assert len(e) == 1 and e[0].startswith("model: ")
