# MySQL `.ibd` Recovery Workflow

## When to Read This File

Read this file when only `.ibd` files are available, when the schema recovery path is unclear, or when the row-dump command must be chosen or adapted.

## Feasibility Checklist

- Treat one run as one logical database.
- Confirm the files are InnoDB file-per-table `.ibd` files.
- Confirm the MySQL family and version if possible.
- Expect better results when table DDL is available from a backup, `SHOW CREATE TABLE`, `.frm`, or MySQL 8 SDI reconstruction.
- Expect partial or failed recovery for encrypted, compressed, corrupted, or partitioned tables.
- Do not claim `.ibd` alone is always enough to rebuild a runnable database.

## Recovery Decision Path

### Path 1: DDL already exists

Use this path when you already have schema-only SQL or can export it from another environment.

1. Save one schema file per table as `<table>.sql`.
2. Place those files in a schema directory.
3. Run the bundled script with `--schema-sql-dir`.

### Path 2: A row-dump tool can emit SQL from `.ibd`

Use this path when a tool such as `ibd2sql` or an internal wrapper can print SQL to stdout for a single `.ibd`.

Command template rules:

- Use `{ibd}`, `{table}`, and `{database}` placeholders only.
- Quote `{ibd}` in the template.
- Prefer one `.ibd` per command invocation.
- Treat the template as trusted input because it is executed through the local shell.

Examples:

```powershell
ibd2sql "{ibd}"
```

```powershell
python C:\tools\ibd2sql.py "{ibd}"
```

Then run:

```powershell
python scripts/recover_ibd_to_sql.py D:\dump\ibd `
  --database appdb `
  --output-root D:\dump\restored `
  --dump-command 'ibd2sql "{ibd}"'
```

### Path 3: Only metadata can be recovered

Use this path when rows cannot be dumped directly but table metadata can still be reconstructed.

1. Extract or rebuild `CREATE TABLE` statements first.
2. Save them as `<table>.sql`.
3. Use the bundled script later to package row SQL after a separate tool produces it.

### Path 4: Recovery is uncertain or unsupported

Pause and reassess when:

- the dump tool returns no SQL
- table names collide across the input set
- the tablespace is encrypted or compressed
- deleted-row recovery requires specialized tooling
- the recovered SQL clearly lacks DDL or key data

## Output Layout

The bundled script always creates a database-named folder:

```text
output-root/
  appdb/
    orders.sql
    users.sql
    restore_all.sql
    recovery_report.json
```

- `orders.sql`, `users.sql`: per-table output with source comments and optional prepended schema
- `restore_all.sql`: combined restore bundle with `CREATE DATABASE`, `USE`, and foreign key guards unless disabled
- `recovery_report.json`: machine-readable summary of commands, paths, and failures

## Validation Tips

- Open `recovery_report.json` first when a run fails.
- Check whether each table file contains both DDL and data statements.
- Dry-run first when validating folder layout or command templates.
- Load the output into a disposable MySQL instance before treating the recovery as complete.
