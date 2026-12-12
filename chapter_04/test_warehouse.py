from dotenv import load_dotenv
from databricks.sdk import WorkspaceClient

load_dotenv()
w = WorkspaceClient()

for wh in w.warehouses.list():
    print("WAREHOUSE:", wh.name, wh.id, wh.state, wh.warehouse_type)
    wid = wh.id

for sql in ["SELECT 1", "SELECT COUNT(*) FROM lumenbank.silver.customers"]:
    r = w.statement_execution.execute_statement(
        statement=sql, warehouse_id=wid, wait_timeout="50s"
    )
    print(sql, "->", r.status.state)
    if r.status.error:
        print("   error code:", r.status.error.error_code)
        print("   message   :", r.status.error.message)
    else:
        print("   result    :", r.result.data_array)