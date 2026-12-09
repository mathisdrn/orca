# AGENTS.md - transformation/

Typed Python/Ibis transformations compiled to DuckLake views and tables.

## Engine API & structure
- `engine/sql.py`: Pure `sqlglot` AST builders for dynamic DDL/DML (`ALTER TABLE ADD COLUMN`, `MERGE INTO`, `DELETE + INSERT`, and two-step `SCD2`), DuckDB relation/comment helpers, and `uniqueness_expr` Ibis duplicate-count expressions.
- `engine/compiler.py`: Domain-agnostic, Dagster-free compiler & registry (`register_dlt_source`, `@model`, `doc`, `get_models`, `reset_registry`, `ModelDefinition`) running in a `UTC` in-memory DuckDB binder.
- `engine/executor.py`: Transactional `UTC` DuckDB/DuckLake materialization (`materialize_model`, `MaterializationStats`) with staging, empty-delta short-circuiting, schema evolution, Ibis single-pass check/watermark aggregations, and pre-commit check rollback.
- `models/sources.py`: Register upstream `dlt` sources with `register_dlt_source(source, db_schema="raw")` to expose unbound `ibis.Table` contracts (preserving `dlt` column `"description"` metadata).
- `models/<layer>.py` (e.g., `models/marts.py`): Define models with `@model(db_schema=..., materialized=..., primary_key=..., unique=..., not_null=...)` returning an `ibis.Table` (extracting reusable row-level Ibis helpers such as `extract_domain` and `classify_story` in the marts layer). Chain upstream models via `<model>.table`. `orchestration/definitions.py` loads model modules explicitly via `get_models(marts)`.

## Column documentation (main pattern)
- Keep `@model(...)` focused on table/materialization config (`db_schema`, `materialized`, `primary_key`, `unique`, `not_null`).
- Declare source column `"description"` values once in `dlt` (`ingestion/hackernews.py`): direct pass-through columns (`author=_.author`) inherit descriptions automatically from `dlt` and upstream `@model`s.
- Use `doc(expr, "...")` inline inside `.select()`, `.mutate()`, or `.aggregate()` for renamed, derived, or overridden columns (`columns={...}` on `@model` remains available only as an optional override):
  ```python
  @model(db_schema="marts", materialized="view", primary_key="story_id")
  def stories() -> ibis.Table:
      """Hacker News stories."""
      return raw_items.filter(_.type == "story").select(
          story_id=doc(_.item_id, "Unique identifier of the story."),
          author=_.author,  # inherited from dlt / upstream model
      )
  ```

## Materialization modes
- `view` (default) and `table`: Atomic single-transaction `CREATE OR REPLACE` + `COMMENT ON`.
- `incremental`: Supports `incremental_strategy="merge"` (default, requires `primary_key`) and `"delete_insert"` (requires `incremental_key`), with optional `lookback`, nullable-safe additive `ADD COLUMN`, and `full_refresh=True` via Dagster config.
- `scd2`: Tracks `valid_from`, `valid_to`, and `is_current` in `changes` or `snapshot` mode (`primary_key`, optional `tracked_columns` and `valid_from_col`).

## Conventions & verification
- Use `ibis` expressions (`from ibis import _`) instead of raw SQL or `SELECT *`.
- Give each `@model` a docstring, column descriptions via `doc(...)` or upstream inheritance, and checks via `primary_key=`, `unique=`, and `not_null=`.
- Validate types, schemas, and DDL offline with `uv run dg check defs`; run local tests with `uv run pytest`; materialize with `uv run dg launch --assets "group:marts"`.
