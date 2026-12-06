from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker

SEED = 42
START, END = date(2026, 9, 1), date(2026, 11, 30)
N_CUSTOMERS = 1000
OUT = Path("data/clean")

rng = np.random.default_rng(SEED)
Faker.seed(SEED)
fake = Faker("en_IN")

# --- branches ---
cities = [("Mumbai", "MH"), ("Delhi", "DL"), ("Bengaluru", "KA"), ("Chennai", "TN"),
          ("Hyderabad", "TS"), ("Pune", "MH"), ("Kolkata", "WB"), ("Ahmedabad", "GJ"),
          ("Jaipur", "RJ"), ("Kochi", "KL")]

branches = pd.DataFrame([
    {"branch_id": f"B{i+1:03d}", "branch_name": f"LumenBank {c}", "city": c, "state": s,
     "opened_date": fake.date_between("-15y", "-3y")}
    for i, (c, s) in enumerate(cities)])

# --- products ---
products = pd.DataFrame(
    [("P001", "Everyday Savings", "savings", "INR", 0),
     ("P002", "Business Current", "current", "INR", 250),
     ("P003", "Global Savings USD", "savings", "USD", 5),
     ("P004", "Euro Travel Account", "savings", "EUR", 5),
     ("P005", "Sterling Saver", "savings", "GBP", 5)],
    columns=["product_id", "product_name", "category", "currency", "monthly_fee"])

# --- customers ---
customers = pd.DataFrame({
    "customer_id": [f"C{i+1:05d}" for i in range(N_CUSTOMERS)],
    "full_name": [fake.name() for _ in range(N_CUSTOMERS)],
    "email": [f"{fake.user_name()}{i}@example.com" for i in range(N_CUSTOMERS)],
    "phone": [fake.phone_number() for _ in range(N_CUSTOMERS)],
    "date_of_birth": [fake.date_of_birth(minimum_age=18, maximum_age=80) for _ in range(N_CUSTOMERS)],
    "kyc_status": rng.choice(["verified", "pending"], p=[0.92, 0.08], size=N_CUSTOMERS),
    "home_branch_id": rng.choice(branches.branch_id, size=N_CUSTOMERS),
    "created_at": [fake.date_between(date(2022, 1, 1), date(2026, 8, 1)) for _ in range(N_CUSTOMERS)],
})

# --- accounts (1-3 per customer) ---
rows = []
for c in customers.itertuples():
    for _ in range(rng.choice([1, 2, 3], p=[0.6, 0.3, 0.1])):
        p = products.iloc[rng.integers(len(products))]
        rows.append({"customer_id": c.customer_id, "product_id": p.product_id,
                     "branch_id": c.home_branch_id, "currency": p.currency,
                     "open_date": c.created_at + pd.Timedelta(days=int(rng.integers(0, 31))),
                     "status": rng.choice(["active", "closed"], p=[0.93, 0.07])})
accounts = pd.DataFrame(rows)
accounts.insert(0, "account_id", [f"A{i+1:07d}" for i in range(len(accounts))])

# --- fx_rates (INR is the base currency) ---
days = pd.date_range(START, END)
fx = []
for ccy, base in [("USD", 83.0), ("EUR", 90.0), ("GBP", 105.0)]:
    walk = base + np.cumsum(rng.normal(0, 0.15, len(days)))
    fx += [{"rate_date": d.date(), "from_ccy": ccy, "to_ccy": "INR", "rate": round(r, 4)}
           for d, r in zip(days, walk)]
fx_rates = pd.DataFrame(fx)

# --- transactions (active accounts only) ---
active = accounts[accounts.status == "active"]
counts = rng.integers(5, 40, size=len(active))
acct = np.repeat(active.account_id.values, counts)
ccy = np.repeat(active.currency.values, counts)
n = len(acct)
secs = rng.integers(0, (END - START).days * 86400 + 86399, size=n)
amount = rng.lognormal(7, 1, size=n)
amount = np.maximum(np.where(ccy == "INR", amount, amount / 80), 1).round(2)
txns = pd.DataFrame({
    "account_id": acct,
    "txn_ts": pd.Timestamp(START) + pd.to_timedelta(secs, unit="s"),
    "amount": amount,
    "currency": ccy,
    "txn_type": rng.choice(["credit", "debit"], p=[0.4, 0.6], size=n),
    "channel": rng.choice(["UPI", "Card", "NetBanking", "ATM", "Branch"], size=n),
    "merchant_category": rng.choice(["groceries", "fuel", "travel", "utilities", "salary", "dining"], size=n),
}).sort_values("txn_ts").reset_index(drop=True)
txns.insert(0, "txn_id", [f"T{i+1:08d}" for i in range(n)])

# --- balances: opening balance + net of transactions, never negative ---
signed = np.where(txns.txn_type == "credit", txns.amount, -txns.amount)
net = pd.Series(signed).groupby(txns.account_id.values).sum()
opening = rng.uniform(50_000, 200_000, size=len(accounts))
opening = np.where(accounts.currency == "INR", opening, opening / 80)
accounts["net"] = accounts.account_id.map(net).fillna(0).values
opening = opening + np.maximum(0, -(opening + accounts.net))
accounts["opening_balance"] = opening.round(2)
accounts["balance"] = (accounts.opening_balance + accounts.net).round(2)
accounts = accounts.drop(columns="net")

# --- write ---
OUT.mkdir(parents=True, exist_ok=True)
tables = dict(branches=branches, products=products, customers=customers,
              accounts=accounts, transactions=txns, fx_rates=fx_rates)
for name, df in tables.items():
    df.to_csv(OUT / f"{name}.csv", index=False)
    print(f"{name:13s} {len(df):>7,} rows")