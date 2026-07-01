---
name: mysql-ibd-sql-recovery
description: Recover runnable SQL from MySQL InnoDB `.ibd` files and package the output into a database-named folder. Use when Codex needs to work with file-per-table recovery artifacts, run or wrap tools such as `ibd2sql`, combine recovered table SQL into a single restore script, or guide `.ibd` recovery when table DDL, MySQL version, or tool choice must be validated first. Also use when the request is in Chinese and asks to recover MySQL `.ibd` data, restore tables, or generate SQL from `.ibd` files.
---

# MySQL IBD SQL Recovery

Recover SQL from one database worth of `.ibd` files and place the result in `output-root/<database>/`. Use the bundled script to standardize output layout, capture recovery metadata, and generate a combined `restore_all.sql`.

## Quick Start

1. Confirm the `.ibd` files belong to one logical database for this run.
2. Confirm how table DDL will be recovered.
   - If `CREATE TABLE` statements already exist, place them in a directory as `<table>.sql`.
   - If schema recovery is unclear, read [references/recovery-workflow.md](references/recovery-workflow.md) before continuing.
3. Run the bundled script with a row-dump command that can emit SQL for a single `.ibd` file.

```powershell
python scripts/recover_ibd_to_sql.py D:\dump\ibd `
  --database appdb `
  --output-root D:\dump\restored `
  --dump-command 'ibd2sql "{ibd}"' `
  --schema-sql-dir D:\dump\schema
```

4. Inspect `recovery_report.json` and `restore_all.sql` under `D:\dump\restored\appdb\`.

## Workflow

### 1. Validate recovery prerequisites

Confirm the MySQL family, version, row format, and whether the tablespace is encrypted, compressed, partitioned, or visibly corrupted. Do not promise full recovery from `.ibd` alone when table metadata is missing or unsupported features are involved.

### 2. Choose the recovery path

Use a row-dump tool that prints SQL to stdout for one `.ibd` file at a time. If the tool choice or DDL recovery path is uncertain, read [references/recovery-workflow.md](references/recovery-workflow.md).

### 3. Package output with the bundled script

Use [scripts/recover_ibd_to_sql.py](scripts/recover_ibd_to_sql.py) to:

- discover `.ibd` inputs
- create the required `output-root/<database>/` directory
- write one SQL file per table
- assemble `restore_all.sql`
- save `recovery_report.json` with commands, paths, and failures

Prefer `--schema-sql-dir` when DDL comes from a backup, `.frm`, SDI extraction, or manual reconstruction. The script prepends those schema files to the corresponding table SQL.

### 4. Validate the generated SQL

Check whether each table file contains the expected DDL and data statements. If the dump tool only outputs row inserts, make sure the schema directory is present before treating `restore_all.sql` as restorable.

## Output Rules

Always place generated SQL under a folder named after the database: `output-root/<database>/`. Expect this layout:

```text
output-root/
  appdb/
    orders.sql
    users.sql
    restore_all.sql
    recovery_report.json
```

If the database name contains filesystem-invalid characters, let the script sanitize only the folder name while preserving the original database identifier inside the SQL statements and report.

## Read More When Needed

- Read [references/recovery-workflow.md](references/recovery-workflow.md) when you only have `.ibd` files, when schema recovery is unclear, or when the row-dump command must be selected or adapted.
