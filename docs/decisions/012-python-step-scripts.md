# 012. One Python script per pipeline step, with the SQL inside

Supersedes the code layout of earlier records and, in part,
[002](002-local-ducklake-batches.md): Bronze and Silver now commit separately.

## Context and problem

The pipeline was split into `scripts/` (entry points plus a `lakehouse/`
package of eight modules and a `reporting/` package) and `sql/` (35 files in
six folders). To follow one step you had to jump between an entry point,
`catalog.py`, `sources.py`, `validation.py` and several SQL files. The team
found it hard to see what each DAG task did. The course examples write SQL
inside Python (`con.execute("""...""").fetchdf()`).

A daily file was also committed to Bronze and Silver in one transaction. A
change to a Silver rule then needed a reload from the raw file, and Bronze and
Silver were not visible as separate steps.

## Decision

- One script per DAG task, readable top to bottom: `download_data.py`,
  `create_tables.py`, `load_bronze.py`, `bronze_to_silver.py`,
  `silver_to_gold.py`, `gravity_model.py`, `render_report.py`.
- SQL lives in those scripts, in functions or constants next to the Python
  that runs it. No `.sql` files.
- `common.py` is the only shared module: paths, source file names, `ENUM`
  domains, `connect()` and `run_checks()`.
- Bronze and Silver commit in separate transactions. `mobility_loads` and
  `reference_load` get a `layer` column (`bronze`, `silver`); Silver reads the
  Bronze day and must keep the total recorded by Bronze.
- The logical model (`ENUM`, keys, `NOT NULL`) is the DDL in
  `create_tables.py`; the rule of [ADR 008](008-logical-enums-physical-types.md)
  is unchanged.
- `gold_runs` and the Sprint 1 runner are removed. Each Gold step deletes and
  rewrites its window in one transaction, and `gold_overnight_presence` is now
  built by `silver_to_gold.py`.

## Alternatives considered

- **Keep `sql/` and only merge the Python modules.** Fewer modules, but each
  step would still be split across languages and files.
- **One script for the whole pipeline.** Simple to find, but the DAG could not
  show or retry the steps separately.
- **Keep the joint Bronze + Silver commit.** It guarantees both layers have the
  same days, but couples two steps the DAG should show apart.

## Reasons for the decision

- One file per DAG task matches how the pipeline is explained and run.
- SQL next to its Python shows the parameters, the checks and the commit in one
  place.
- With separate commits, Silver can be rebuilt from Bronze, and a Silver
  failure does not discard a valid Bronze load.

## Trade-offs and consequences

- The scripts are longer (the Gold steps are about 400 lines) and SQL editors
  do not highlight it.
- Bronze can contain days that Silver does not have yet. The Gold steps check
  that every day of their window is in Silver.
- Catalogs created before this change need their load records migrated; the
  local catalog was migrated and its Gold tables rebuilt.
- File paths in earlier records refer to the previous layout.
