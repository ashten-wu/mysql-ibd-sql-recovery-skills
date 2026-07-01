#!/usr/bin/env python3
"""Recover or package SQL generated from MySQL .ibd files.

The script standardizes how recovered SQL is written to disk. It does not parse
InnoDB pages itself; instead, it invokes a caller-supplied dump command that can
turn a single .ibd file into SQL on stdout.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

INVALID_WINDOWS_PATH_CHARS = '<>:"/\\|?*'


@dataclass
class TableResult:
    table_name: str
    ibd_path: Path
    sql_path: Path
    command: str | None
    sql_text: str
    schema_path: Path | None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Recover or package SQL from one or more MySQL .ibd files into a "
            "database-named output folder."
        )
    )
    parser.add_argument(
        "input_path",
        help="Path to one .ibd file or a directory containing .ibd files.",
    )
    parser.add_argument(
        "--database",
        required=True,
        help="Logical database name. The script writes output to output-root/<database>/.",
    )
    parser.add_argument(
        "--output-root",
        default=".",
        help="Root folder where the database-named output folder will be created.",
    )
    parser.add_argument(
        "--dump-command",
        help=(
            "Shell command template run once per .ibd file. Supported placeholders: "
            "{ibd}, {table}, {database}. The command must emit SQL to stdout."
        ),
    )
    parser.add_argument(
        "--schema-sql-dir",
        help=(
            "Optional directory containing per-table schema SQL files named "
            "<table>.sql. When present, the schema SQL is prepended to the matching "
            "table output."
        ),
    )
    parser.add_argument(
        "--combined-file-name",
        default="restore_all.sql",
        help="Filename to use for the combined restore script inside the database folder.",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="Search directories recursively for .ibd files.",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=300,
        help="Timeout applied to each dump command invocation.",
    )
    parser.add_argument(
        "--encoding",
        default="utf-8",
        help="Text encoding used when reading and writing SQL.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing per-table SQL files and the combined SQL file.",
    )
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="Keep processing other tables after a dump command failure.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Create the database folder and report without running dump commands.",
    )
    parser.add_argument(
        "--no-combined-file",
        action="store_true",
        help="Skip writing the combined restore_all.sql style file.",
    )
    parser.add_argument(
        "--skip-create-database",
        action="store_true",
        help="Do not prepend CREATE DATABASE and USE statements to the combined file.",
    )
    parser.add_argument(
        "--skip-foreign-key-guards",
        action="store_true",
        help="Do not wrap the combined file with FOREIGN_KEY_CHECKS guards.",
    )
    return parser


def sanitize_folder_name(name: str) -> str:
    sanitized = "".join("_" if char in INVALID_WINDOWS_PATH_CHARS else char for char in name)
    sanitized = sanitized.rstrip(" .")
    return sanitized or "database"


def escape_identifier(name: str) -> str:
    return name.replace("`", "``")


def discover_ibd_files(input_path: Path, recursive: bool) -> list[Path]:
    if not input_path.exists():
        raise FileNotFoundError(f"Input path does not exist: {input_path}")

    if input_path.is_file():
        if input_path.suffix.lower() != ".ibd":
            raise ValueError(f"Expected a .ibd file, got: {input_path}")
        return [input_path.resolve()]

    pattern = "**/*.ibd" if recursive else "*.ibd"
    files = sorted(path.resolve() for path in input_path.glob(pattern) if path.is_file())
    if not files:
        raise FileNotFoundError(f"No .ibd files found under: {input_path}")
    return files


def detect_duplicate_table_names(ibd_files: list[Path]) -> list[str]:
    duplicates = Counter(path.stem for path in ibd_files)
    return sorted(name for name, count in duplicates.items() if count > 1)


def autodetect_dump_command() -> str | None:
    if shutil.which("ibd2sql"):
        return 'ibd2sql "{ibd}"'
    return None


def load_schema_sql(schema_dir: Path | None, table_name: str, encoding: str) -> tuple[Path | None, str | None]:
    if schema_dir is None:
        return None, None

    candidate = schema_dir / f"{table_name}.sql"
    if not candidate.exists():
        return None, None
    return candidate.resolve(), candidate.read_text(encoding=encoding)


def ensure_writable_output(path: Path, overwrite: bool) -> None:
    if path.exists() and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite existing file: {path}. Pass --overwrite to replace it."
        )


def render_command(template: str, ibd_path: Path, table_name: str, database: str) -> str:
    try:
        return template.format(
            ibd=str(ibd_path),
            table=table_name,
            database=database,
        )
    except KeyError as error:
        raise ValueError(
            f"Unknown placeholder in dump command template: {error}. "
            "Use only {ibd}, {table}, and {database}."
        ) from error


def run_dump_command(command: str, timeout_seconds: int, encoding: str) -> str:
    completed = subprocess.run(
        command,
        shell=True,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        encoding=encoding,
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"Dump command failed with exit code {completed.returncode}: {completed.stderr.strip()}"
        )
    if not completed.stdout.strip():
        raise RuntimeError("Dump command completed successfully but emitted no SQL to stdout.")
    return completed.stdout


def compose_table_sql(
    table_name: str,
    ibd_path: Path,
    data_sql: str,
    schema_sql: str | None,
) -> str:
    parts = [
        f"-- Table: {table_name}\n",
        f"-- Source IBD: {ibd_path}\n\n",
    ]
    if schema_sql:
        parts.append(f"-- Prepended schema for {table_name}\n")
        parts.append(schema_sql.rstrip() + "\n\n")
    parts.append(data_sql.rstrip() + "\n")
    return "".join(parts)


def compose_combined_sql(
    database: str,
    results: list[TableResult],
    skip_create_database: bool,
    skip_foreign_key_guards: bool,
) -> str:
    lines = [
        "-- Combined restore script generated by recover_ibd_to_sql.py\n",
        f"-- Database: {database}\n\n",
    ]

    if not skip_create_database:
        escaped = escape_identifier(database)
        lines.append(f"CREATE DATABASE IF NOT EXISTS `{escaped}`;\n")
        lines.append(f"USE `{escaped}`;\n\n")

    if not skip_foreign_key_guards:
        lines.append("SET FOREIGN_KEY_CHECKS=0;\n\n")

    for result in results:
        lines.append(f"-- Begin table `{result.table_name}`\n")
        lines.append(result.sql_text.rstrip() + "\n")
        lines.append(f"-- End table `{result.table_name}`\n\n")

    if not skip_foreign_key_guards:
        lines.append("SET FOREIGN_KEY_CHECKS=1;\n")

    return "".join(lines)


def write_report(
    report_path: Path,
    database: str,
    output_database_dir_name: str,
    input_path: Path,
    dump_command_template: str | None,
    schema_sql_dir: Path | None,
    results: list[TableResult],
    failures: list[dict[str, str]],
    encoding: str,
) -> None:
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "database": database,
        "output_database_dir_name": output_database_dir_name,
        "input_path": str(input_path),
        "dump_command_template": dump_command_template,
        "schema_sql_dir": str(schema_sql_dir) if schema_sql_dir else None,
        "tables": [
            {
                "table_name": result.table_name,
                "ibd_path": str(result.ibd_path),
                "sql_path": str(result.sql_path),
                "command": result.command,
                "schema_path": str(result.schema_path) if result.schema_path else None,
            }
            for result in results
        ],
        "failures": failures,
    }
    report_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding=encoding,
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    input_path = Path(args.input_path).expanduser().resolve()
    output_root = Path(args.output_root).expanduser().resolve()
    schema_sql_dir = (
        Path(args.schema_sql_dir).expanduser().resolve()
        if args.schema_sql_dir
        else None
    )

    if schema_sql_dir and not schema_sql_dir.is_dir():
        parser.error(f"--schema-sql-dir is not a directory: {schema_sql_dir}")

    try:
        ibd_files = discover_ibd_files(input_path, args.recursive)
    except (FileNotFoundError, ValueError) as error:
        parser.error(str(error))

    duplicate_table_names = detect_duplicate_table_names(ibd_files)
    if duplicate_table_names:
        parser.error(
            "Found duplicate table names in the input set: "
            + ", ".join(duplicate_table_names)
            + ". Split the run or rename inputs before continuing."
        )

    dump_command_template = args.dump_command or autodetect_dump_command()
    if not dump_command_template and not args.dry_run:
        parser.error(
            "No dump command available. Pass --dump-command or install an ibd2sql "
            "binary discoverable on PATH."
        )

    database_dir_name = sanitize_folder_name(args.database)
    database_dir = output_root / database_dir_name
    database_dir.mkdir(parents=True, exist_ok=True)

    results: list[TableResult] = []
    failures: list[dict[str, str]] = []

    for ibd_path in ibd_files:
        table_name = ibd_path.stem
        schema_path, schema_sql = load_schema_sql(schema_sql_dir, table_name, args.encoding)

        command = None
        try:
            if args.dry_run:
                data_sql = f"-- Dry run: skip dump command for {table_name}\n"
            else:
                command = render_command(dump_command_template, ibd_path, table_name, args.database)
                data_sql = run_dump_command(command, args.timeout_seconds, args.encoding)

            sql_text = compose_table_sql(table_name, ibd_path, data_sql, schema_sql)
            sql_path = database_dir / f"{table_name}.sql"
            ensure_writable_output(sql_path, args.overwrite)
            sql_path.write_text(sql_text, encoding=args.encoding)
            results.append(
                TableResult(
                    table_name=table_name,
                    ibd_path=ibd_path,
                    sql_path=sql_path,
                    command=command,
                    sql_text=sql_text,
                    schema_path=schema_path,
                )
            )
        except Exception as error:
            failures.append(
                {
                    "table_name": table_name,
                    "ibd_path": str(ibd_path),
                    "command": command,
                    "error": str(error),
                }
            )
            if not args.continue_on_error:
                break

    if results and not args.no_combined_file:
        combined_path = database_dir / args.combined_file_name
        ensure_writable_output(combined_path, args.overwrite)
        combined_sql = compose_combined_sql(
            args.database,
            results,
            args.skip_create_database,
            args.skip_foreign_key_guards,
        )
        combined_path.write_text(combined_sql, encoding=args.encoding)

    report_path = database_dir / "recovery_report.json"
    write_report(
        report_path=report_path,
        database=args.database,
        output_database_dir_name=database_dir_name,
        input_path=input_path,
        dump_command_template=dump_command_template,
        schema_sql_dir=schema_sql_dir,
        results=results,
        failures=failures,
        encoding=args.encoding,
    )

    print(f"Output directory: {database_dir}")
    print(f"Generated table SQL files: {len(results)}")
    print(f"Failures: {len(failures)}")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
