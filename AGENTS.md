OBJETIVO:
El objetivo del proyecto es completar los sprints que estan dentro del archivo project.pdf siguiendo tambien las especificaciones que se piden ahi, vamos a trabajar segun los sprints especificados ahi por tanto revisalo y analizar por que punto vamos
La arquitectura tiene que ser clara, diviendo bien las responsabilidades y las funcionalidades de cada parte, esto incluye la documentacion


MAINTAINING AGENTS.md:
Keep this file updated when important project conventions, architectural rules, or development workflows change.

Only store information that is useful for future development sessions.

Avoid temporary notes, implementation histories, and redundant information.

Never remove existing instructions without a justified reason and without asking the user first

DOCUMENTATION:
Keep the README as an index. Use `docs/lakehouse.md` for data architecture (layers, schema, design decisions), `docs/code-map.md` for code architecture (what each step script in `scripts/` does and how a run flows), `docs/bronze-to-silver.md` for transformation rules, `docs/tables/` for table cards, `docs/runbook.md` for execution, `docs/sprint3.md` for the BQ1 and BQ2 results and `docs/floating-population.md` for the BQ3 questions and results.
Record significant technical decisions in docs/decisions/.
Each record should explain:
- Context and problem
- Decision made
- Alternatives considered
- Reasons for the decision
- Trade-offs and consequences
- Do not create ADRs for trivial implementation details.

Preserve historical decisions. If a decision changes, create a new ADR that supersedes the previous one.

PROGRESS TRACKING:
- Maintain docs/progress.md with the current project status, completed milestones, blockers, and next steps.
- Update it after significant tasks, not after every small code change.
- Remove outdated pending tasks when they are completed.

ENGINEERING PRINCIPLES:
- One Python script per pipeline step in `scripts/` (download, create tables, load Bronze, Bronze to Silver, Silver to Gold, gravity model, floating population, report, floating population report), each readable top to bottom. Write the SQL inside the script with `con.execute("""...""")`, as in the course examples; no `.sql` files and no extra helper modules. `scripts/common.py` is the only shared module (paths, source files, `ENUM` domains, `gold_rules()` for the day types and `zone_levels` shared by the Gold steps, `connect()`, `run_checks()`) (ADR 012, ADR 014).
- Preserve existing working code and documentation.
- Prefer simple, maintainable solutions over unnecessary abstractions.
- Use notebooks primarily for exploration, prototyping and visualization.
- Notebooks `01`–`08` are a simplified, standalone version of Sprints 1–2 for teaching and presenting (own catalog in `data/notebook_lake/`, sample week, Gold at municipality level). Keep them short and simple; they do not replace the pipeline in `scripts/`.
- Bronze and Silver commit in separate transactions: each daily file is committed with its `mobility_loads` row for that layer, and the reference tables with their `reference_load` row. Use the load records to skip completed work on retries. Each Gold step replaces its window in one transaction.
- The Airflow DAG in `dags/` runs the step scripts in order for the original sample week; every step also takes a longer window of loaded days.
- Keep the non-SQL model steps small and inside their step: k-means day clustering in `silver_to_gold.py` and the log-linear gravity fit in `gravity_model.py` (ADR 010, ADR 011, ADR 013).
- BQ3 (floating population) is built by `floating_population.py` from Silver only, and reported by `render_floating_report.py` in one offline HTML file whose charts (SVG) and maps (canvas) are drawn by its embedded script, with no chart or map library. The presence ratio divides people sleeping in a zone by its MITMA residents; a night is dated by the morning after; patterns and flows are kept per meteorological season, year and whole window (ADR 014, ADR 015).
- Gold and the report cover the three MITMA levels: districts, municipalities and GAU. The nightly BQ3 tables also cover provinces and communities (ADR 015).
- Require complete daily inputs for Sprint 3. Use `--allow-missing-days` explicitly for incremental ranges with documented gaps.
- Never silently change table schemas, grains or business definitions.
- Silver stores mobility and INE data per MITMA district. Load only the district daily files and derive municipality, GAU, province and community results by grouping through `silver_dim_zone` (ADR 005).
- The Silver and Gold DDL in `scripts/create_tables.py` is the logical model: model finite domains as `ENUM` types (domains in `scripts/common.py`) and declare keys and `NOT NULL` there. The DuckLake tables are created from it (`ENUM` → `VARCHAR`, `NOT NULL` kept); keys and domains are checked before each commit (ADR 008).
- Gold covers trips within Spain only. Foreign zones and `externo` are filtered out of the `zone_levels` table in `silver_to_gold.py` and of the zones in `gravity_model.py` (ADR 009).

DATA QUALITY:
For every relevant transformation, consider:
- Nulls and suppressed observations
- Duplicates
- Invalid identifiers
- Missing dates
- Referential integrity
- Zone mapping consistency
- Unexpected row-count changes
- Conservation of totals when aggregating

GENERAL:
- Keep documentation concise, accurate, and consistent with the code. Not slope, better small lines with clear instructions and decisions, easy to read that long detailed explainations if there are not neccesary
- Do not implement future-sprint infrastructure unless explicitly requested.
- Use the sample week (2023-03-06 to 2023-03-12) for fast local development. Design for incremental ingestion of larger periods, including the complete 2023 reference year.
- Keep documentation in English.
- Each module should have a clear, well-defined responsibility. Separate ingestion, transformation, validation, orchestration, and analytical logic. Avoid duplicating business logic across modules.
- Very important that when you change something in the project the documentation and the code must be in the same page, There can be no inconsistencies between the documentation and the code. Likewise, there can be no inconsistencies between two different documents within the documentation.
