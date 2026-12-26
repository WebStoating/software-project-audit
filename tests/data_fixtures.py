"""A small data model shared by the data-level tests."""


def ok(*evidence):
    return {"evidence": list(evidence), "inferred": False}


def data_model(**over):
    m = {
        "level": "data",
        "scope": None,
        "title": "Shop: data stores",
        "stores": [
            dict(id="sql", name="Shop DB", kind="relational", technology="SQL Server (EF Core)", **ok("src/app.py:1")),
            dict(id="cache", name="Cache", kind="key_value", technology="Redis", **ok("src/app.py:2")),
            dict(id="graph", name="Graph", kind="graph", technology="Neo4j", evidence=[], inferred=True),
        ],
        "entities": [
            dict(id="customers", store="sql", name="Customers", fields=[
                {"name": "Id", "type": "int", "keys": ["PK"], "nullable": False},
                {"name": "Email", "type": "nvarchar(256)", "keys": ["UK"], "nullable": False,
                 "description": "Login email"},
            ], **ok("src/app.py:3")),
            dict(id="orders", store="sql", name="Orders", fields=[
                {"name": "Id", "type": "int", "keys": ["PK"]},
                {"name": "CustomerId", "type": "int", "keys": ["FK"]},
                {"name": "Total", "type": "decimal(18,2)", "description": "Order total"},
            ], **ok("src/app.py:4")),
            dict(id="cart", store="cache", name="cart:{userId}", redis_type="hash", ttl="7d", fields=[],
                 **ok("src/app.py:5")),
            dict(id="person", store="graph", name="Person", fields=[{"name": "name", "type": "string"}],
                 **ok("src/app.py:6")),
        ],
        "relationships": [
            dict(**{"from": "customers", "to": "orders"}, from_cardinality="exactly_one",
                 to_cardinality="zero_or_many", label="places", **ok("src/app.py:7")),
            dict(**{"from": "person", "to": "person"}, from_cardinality="zero_or_many",
                 to_cardinality="zero_or_many", label="FOLLOWS", fields=[{"name": "since", "type": "date"}],
                 evidence=[], inferred=True),
        ],
    }
    m.update(over)
    return m


def entity(m, eid):
    return next(e for e in m["entities"] if e["id"] == eid)
