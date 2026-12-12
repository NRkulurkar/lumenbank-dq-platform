import json
import os
import sys
import time
from pathlib import Path

import yaml
from dotenv import load_dotenv
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementState

load_dotenv()                      # reads DATABRICKS_HOST and DATABRICKS_TOKEN from .env
w = WorkspaceClient()


def pick_warehouse():
    wid = os.getenv("DATABRICKS_WAREHOUSE_ID")
    if wid:
        return wid
    warehouses = list(w.warehouses.list())
    if not warehouses:
        sys.exit("No SQL warehouse found in your workspace.")
    print(f"Using SQL warehouse: {warehouses[0].name}")
    return warehouses[0].id


WAREHOUSE = pick_warehouse()


def run_sql(sql):
    """Run one query on Databricks and return the first cell as a number."""
    r = w.statement_execution.execute_statement(
        statement=sql, warehouse_id=WAREHOUSE, wait_timeout="50s"
    )
    while r.status.state in (StatementState.PENDING, StatementState.RUNNING):
        time.sleep(2)
        r = w.statement_execution.get_statement(r.statement_id)
    if r.status.state != StatementState.SUCCEEDED:
        raise RuntimeError(r.status.error.message if r.status.error else str(r.status.state))
    return float(r.result.data_array[0][0] or 0)


def lit(value):
    """Make a safe SQL text value, e.g. it's -> 'it''s'."""
    text = str(value).replace("\\", "\\\\").replace("'", "''")
    return f"'{text}'"


def build_sql(rule, obj, col):
    """Turn one contract rule into a SQL query that returns ONE number."""
    if rule.get("type") == "sql":
        return rule["query"].replace("{object}", obj)

    metric = rule.get("metric")
    args = rule.get("arguments") or {}

    if metric == "rowCount":
        return f"SELECT COUNT(*) FROM {obj}"

    if metric == "nullValues":
        return f"SELECT COUNT(*) FROM {obj} WHERE {col} IS NULL"

    if metric == "duplicateValues":
        # counts the EXTRA copies, e.g. a key that appears 2 times = 1 duplicate
        return (
            f"SELECT COALESCE(SUM(n - 1), 0) FROM ("
            f"SELECT COUNT(*) AS n FROM {obj} WHERE {col} IS NOT NULL "
            f"GROUP BY {col} HAVING COUNT(*) > 1)"
        )

    if metric == "missingValues":
        values = args.get("missingValues", [None])
        parts = []
        if None in values:
            parts.append(f"{col} IS NULL")
        texts = [v for v in values if v is not None]
        if texts:
            parts.append(f"CAST({col} AS STRING) IN ({', '.join(lit(v) for v in texts)})")
        return f"SELECT COUNT(*) FROM {obj} WHERE " + " OR ".join(parts)

    if metric == "invalidValues":
        bad = []
        if "validValues" in args:
            vals = ", ".join(lit(v) for v in args["validValues"])
            bad.append(f"CAST({col} AS STRING) NOT IN ({vals})")
        if "pattern" in args:
            bad.append(f"NOT (CAST({col} AS STRING) RLIKE {lit(args['pattern'])})")
        return f"SELECT COUNT(*) FROM {obj} WHERE {col} IS NOT NULL AND (" + " OR ".join(bad) + ")"

    return None   # a metric we do not support yet


OPERATORS = {
    "mustBe": lambda a, b: a == b,
    "mustNotBe": lambda a, b: a != b,
    "mustBeGreaterThan": lambda a, b: a > b,
    "mustBeGreaterOrEqualTo": lambda a, b: a >= b,
    "mustBeLessThan": lambda a, b: a < b,
    "mustBeLessOrEqualTo": lambda a, b: a <= b,
}


def check(actual, rule):
    for key, fn in OPERATORS.items():
        if key in rule:
            return fn(actual, rule[key]), f"{key} {rule[key]}"
    return False, "no operator in rule"


def rules_in(contract):
    """Yield (table, column, rule) for every rule in a contract."""
    for table in contract.get("schema", []):
        obj = table["physicalName"]
        for rule in table.get("quality", []):
            yield obj, None, rule
        for prop in table.get("properties", []):
            for rule in prop.get("quality", []):
                yield obj, prop["name"], rule


results = []
for path in sorted(Path("contracts").glob("*.odcs.yaml")):
    contract = yaml.safe_load(path.read_text(encoding="utf-8"))
    for obj, col, rule in rules_in(contract):
        rule_id = rule.get("id", "unnamed")
        sql = build_sql(rule, obj, col)
        if sql is None:
            status, actual, expected = "SKIPPED", None, "unsupported metric"
        else:
            try:
                actual = run_sql(sql)
                ok, expected = check(actual, rule)
                status = "PASS" if ok else "FAIL"
            except Exception as e:
                status, actual, expected = "ERROR", None, str(e)[:120]
        print(f"{status:7} {obj}.{rule_id:32} actual={actual}  ({expected})")
        results.append({
            "table": obj, "column": col, "rule_id": rule_id,
            "dimension": rule.get("dimension"),
            "status": status, "actual": actual, "expected": expected,
        })

Path("data").mkdir(exist_ok=True)
Path("data/contract_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")

failed = [r for r in results if r["status"] == "FAIL"]
print(f"\n{len(results)} rules run, {len(failed)} failed, "
      f"{sum(r['status'] == 'ERROR' for r in results)} errors")