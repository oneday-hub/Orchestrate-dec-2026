from pathlib import Path
import csv
import sqlite3
ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "dataset"
def quoted_identifier(name: str) -> str:
    """Safely quote a SQLite identifier."""
    return '"' + name.replace('"', '""') + '"'
def inspect_requests():
    print("\n" + "=" * 75)
    print("1. MARKETING REQUESTS")
    print("=" * 75)
    for filename in (
        "sample_marketing_requests.csv",
        "marketing_requests.csv",
    ):
        path = DATASET / filename
        if not path.exists():
            continue
        print(f"\nFile: {filename}")
        with path.open(
            "r", encoding="utf-8-sig", newline=""
        ) as file:
            reader = csv.DictReader(file)
            print("Columns:", reader.fieldnames)
            matches = [
                row for row in reader
                if row.get("case_id") == "case_01"
            ]
        if matches:
            for row in matches:
                for key, value in row.items():
                    print(f"  {key}: {value}")
        else:
            print("case_01 not found in this file.")
def inspect_briefs():
    print("\n" + "=" * 75)
    print("2. CAMPAIGN BRIEFS")
    print("=" * 75)
    brief_dir = DATASET / "campaign_briefs"
    if not brief_dir.exists():
        print("Campaign brief directory missing.")
        return
    files = sorted(
        path for path in brief_dir.rglob("*")
        if path.is_file()
    )
    for path in files:
        print(
            f"{path.relative_to(DATASET)} "
            f"({path.stat().st_size} bytes)"
        )
    matches = [
        path for path in files
        if "campaign_03" in path.name.lower()
    ]
    if not matches:
        print("\nNo filename directly matched campaign_03.")
        print("We will investigate the naming convention next.")
        return
    for path in matches:
        print(f"\n--- CONTENT: {path.name} ---")
        if path.suffix.lower() in {
            ".md", ".txt", ".json", ".yaml", ".yml", ".csv"
        }:
            try:
                content = path.read_text(encoding="utf-8-sig")
                print(content[:15000])
            except UnicodeDecodeError:
                print("Could not decode as UTF-8.")
        else:
            print("Non-text brief; inspect its format separately.")
def inspect_database(path: Path):
    print("\n" + "-" * 75)
    print(f"DATABASE: {path.name}")
    print("-" * 75)
    # Open read-only: this inspector must never mutate source databases.
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        conn.row_factory = sqlite3.Row
        objects = conn.execute("""
            SELECT name, type, sql
            FROM sqlite_master
            WHERE type IN ('table', 'view')
              AND name NOT LIKE 'sqlite_%'
            ORDER BY type, name
        """).fetchall()
        if not objects:
            print("No tables or views found.")
            return
        for obj in objects:
            table = obj["name"]
            quoted = quoted_identifier(table)
            count = conn.execute(
                f"SELECT COUNT(*) FROM {quoted}"
            ).fetchone()[0]
            print(f"\n{obj['type'].upper()}: {table}")
            print(f"Row count: {count}")
            columns = conn.execute(
                f"PRAGMA table_info({quoted})"
            ).fetchall()
            print("Columns:")
            for col in columns:
                print(
                    f"  {col['name']:<35} "
                    f"type={col['type']:<15} "
                    f"not_null={col['notnull']} "
                    f"primary_key={col['pk']} "
                    f"default={col['dflt_value']}"
                )
            foreign_keys = conn.execute(
                f"PRAGMA foreign_key_list({quoted})"
            ).fetchall()
            if foreign_keys:
                print("Foreign keys:")
                for fk in foreign_keys:
                    print(
                        f"  {fk['from']} -> "
                        f"{fk['table']}.{fk['to']}"
                    )
            indexes = conn.execute(
                f"PRAGMA index_list({quoted})"
            ).fetchall()
            if indexes:
                print("Indexes:")
                for index in indexes:
                    print(
                        f"  {index['name']} "
                        f"(unique={index['unique']})"
                    )
            if obj["sql"]:
                print("DDL:")
                print(obj["sql"])
def inspect_starter_files():
    print("\n" + "=" * 75)
    print("3. STARTER FILES")
    print("=" * 75)
    for relative in (
        "code/main.py",
        "code/evaluation/main.py",
        "code/evaluation/evaluation.md",
        "code/evaluation/usage_report.md",
    ):
        path = ROOT / relative
        if path.exists():
            print(f"{relative}: {path.stat().st_size} bytes")
        else:
            print(f"{relative}: MISSING")
def main():
    print("LAYER 1: READ-ONLY DATA DISCOVERY")
    print("Repository:", ROOT)
    print("Dataset:", DATASET)
    if not DATASET.exists():
        raise FileNotFoundError(
            f"Dataset not found: {DATASET}"
        )
    inspect_starter_files()
    inspect_requests()
    inspect_briefs()
    print("\n" + "=" * 75)
    print("4. SQLITE DATABASE SCHEMAS")
    print("=" * 75)
    databases = sorted(DATASET.glob("*.sqlite"))
    if not databases:
        print("No SQLite databases found.")
        return
    for database in databases:
        inspect_database(database)
    print("\n" + "=" * 75)
    print("DISCOVERY COMPLETE")
    print("No source database or CSV file was modified.")
    print("=" * 75)
if __name__ == "__main__":
    main()
