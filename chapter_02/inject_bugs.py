import json
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 7
CLEAN, BUGGED = Path("data/clean"), Path("data/bugged")
rng = np.random.default_rng(SEED)
manifest = []


def load(name):
    return pd.read_csv(CLEAN / f"{name}.csv")


def record(bug_id, title, table, rule, agent, keys):
    keys = [str(k) for k in keys]
    manifest.append({"bug_id": bug_id, "title": title, "table": table, "rule": rule,
                     "expected_agent": agent, "affected_rows": len(keys), "keys": keys})


customers, accounts, txns = load("customers"), load("accounts"), load("transactions")
fx, branches, products = load("fx_rates"), load("branches"), load("products")

# warehouse dimension built from the CLEAN accounts (before we corrupt anything)
dim = accounts[["account_id", "customer_id", "product_id", "branch_id", "status", "balance"]].copy()
dim.insert(0, "account_sk", range(1, len(dim) + 1))
dim["load_ts"] = "2026-11-30 02:00:00"

# 1. null and blank customer emails (blank = a single space, because CSV can't tell "" from null)
idx = rng.choice(customers.index, size=60, replace=False)
customers.loc[idx[:40], "email"] = np.nan
customers.loc[idx[40:], "email"] = " "
record(1, "Null and blank customer emails", "customers", "email is complete",
       "Profiler, Rule Writer", customers.loc[idx, "customer_id"])

# 2. account status outside the contract (allowed: active, closed)
idx = rng.choice(accounts.index, size=40, replace=False)
accounts.loc[idx, "status"] = rng.choice(["Actv", "ACTIVE ", "act", "closed!"], size=40)
record(2, "Account status outside contract", "accounts", "status in (active, closed)",
       "Rule Writer", accounts.loc[idx, "account_id"])

# pick disjoint transaction rows for bugs 8, 4 and 3
credit_idx = rng.choice(txns.index[txns.txn_type == "credit"], size=30, replace=False)
pool = txns.index.difference(credit_idx)
orphan_idx = rng.choice(pool, size=40, replace=False)
pool = pool.difference(orphan_idx)
dup_idx = rng.choice(pool, size=50, replace=False)

# 8. negative amounts on deposits (credits)
txns.loc[credit_idx, "amount"] = -txns.loc[credit_idx, "amount"]
record(8, "Negative amount on deposit transactions", "transactions",
       "amount > 0 when txn_type = credit", "Rule Writer", txns.loc[credit_idx, "txn_id"])

# 4. transactions pointing to accounts that do not exist
txns.loc[orphan_idx, "account_id"] = [f"A9{rng.integers(0, 10**6):06d}" for _ in orphan_idx]
record(4, "Orphan transactions (account does not exist)", "transactions",
       "account_id exists in accounts", "Rule Writer, Root-Cause", txns.loc[orphan_idx, "txn_id"])

# 3. duplicate transaction ids after a re-run of the load
dups = txns.loc[dup_idx]
txns = pd.concat([txns, dups], ignore_index=True)
record(3, "Duplicate transaction ids after load re-run", "transactions",
       "txn_id is unique", "Rule Writer", dups.txn_id)

# 7. stale fx_rates: no rows for the last 2 days
cutoff = "2026-11-29"
removed = fx[fx.rate_date >= cutoff]
fx = fx[fx.rate_date < cutoff]
record(7, "Stale fx_rates (no rows for the latest days)", "fx_rates",
       "latest rate_date is within 1 day of today", "Rule Writer", sorted(removed.rate_date.unique()))

# 6. accounts missing from dim_account + balances that differ
missing = rng.choice(dim.index, size=25, replace=False)
diff = rng.choice(dim.index.difference(missing), size=20, replace=False)
dim.loc[diff, "balance"] = (dim.loc[diff, "balance"] * 1.05).round(2)
missing_ids = dim.loc[missing, "account_id"]
diff_ids = dim.loc[diff, "account_id"]
dim = dim.drop(missing)
record(6, "Accounts missing from dim_account, and balances that differ", "dim_account",
       "every source account is in dim_account with the same balance", "Reconciler",
       list(missing_ids) + list(diff_ids))

# 5. surrogate key reused after a truncate-reload (two accounts share one account_sk)
pool = dim.index.difference(diff).difference([dim.index[-1]])
chosen = rng.choice(pool, size=10, replace=False)
shifted = dim.account_sk.shift(-1)
dim.loc[chosen, "account_sk"] = shifted.loc[chosen]
dim["account_sk"] = dim.account_sk.astype(int)
record(5, "Surrogate key reused after truncate-reload", "dim_account",
       "account_sk is unique", "Root-Cause", dim.loc[chosen, "account_id"])

# pipeline log: evidence for the Root-Cause agent
run_log = pd.DataFrame([
    ("R001", "load_transactions", "RE-RUN", "2026-11-28 03:15:00", "success", "Retried after timeout; no dedupe step"),
    ("R002", "load_dim_account", "TRUNCATE", "2026-11-29 01:58:00", "success", "Full refresh started"),
    ("R003", "load_dim_account", "RELOAD", "2026-11-29 02:00:00", "success", "Surrogate key sequence restarted"),
    ("R004", "load_fx_rates", "SKIPPED", "2026-11-29 04:00:00", "skipped", "Upstream FX feed unavailable"),
], columns=["run_id", "pipeline", "step", "run_ts", "status", "note"])

# write
BUGGED.mkdir(parents=True, exist_ok=True)
for name, df in dict(customers=customers, accounts=accounts, transactions=txns, fx_rates=fx,
                     branches=branches, products=products, dim_account=dim,
                     pipeline_run_log=run_log).items():
    df.to_csv(BUGGED / f"{name}.csv", index=False)
Path("data/bug_manifest.json").write_text(json.dumps(sorted(manifest, key=lambda m: m["bug_id"]), indent=2))
for m in sorted(manifest, key=lambda m: m["bug_id"]):
    print(f"bug {m['bug_id']}: {m['affected_rows']:>3} rows  {m['title']}")