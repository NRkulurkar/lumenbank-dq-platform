import os
from pathlib import Path

from databricks.sdk import WorkspaceClient
from dotenv import load_dotenv

load_dotenv()
w = WorkspaceClient(host=os.environ["DATABRICKS_HOST"], token=os.environ["DATABRICKS_TOKEN"])

VOLUME = "/Volumes/lumenbank/bronze/raw_files"
SOURCE = Path("data/bugged")

for csv in sorted(SOURCE.glob("*.csv")):
    table = csv.stem
    w.files.create_directory(f"{VOLUME}/{table}")
    w.files.upload_from(f"{VOLUME}/{table}/{csv.name}", str(csv), overwrite=True)
    print(f"uploaded {csv.name} -> {VOLUME}/{table}/")