# AGENTS.md - analytics/

This directory contains semantic models and reporting for the Orca data warehouse.

- `analytics/model.py` exports top-level unbound BSL semantic tables `stories` and `comments` built directly on `transformation.models.marts` (`build_semantic_models(marts.stories.table, marts.comments.table)`), `get_connection()` / `execute_polars()` guarded by a module-level `_DB_LOCK` (`threading.RLock()`), and `validate_semantic_models()` (which dry-runs all grouped and ungrouped dimensions/measures via `ibis.duckdb.connect()` during `dg check defs` and `pytest`).
- `analytics/dashboard.py` runs BSL queries inline right next to each UI section via a single SQL+connection-keyed `@st.cache_data` helper (`_execute_query` / `_run_polars`).
- Keep `analytics/` free of `dagster` and `marimo` imports; `analytics/requirements.txt` includes `dlt[ducklake]` (for `transformation.models.sources` schema definitions) so Streamlit Community Cloud remains minimal.
- On joined BSL semantic tables (`comments`), define measures against raw table columns rather than derived dimensions to avoid compile-time `AttributeError` scope errors, and call `.to_untagged()` after `.aggregate()` / `.order_by()` / `.limit()` before post-aggregate `.mutate()` or `.select()`.
- Keep `day=_.created_at.truncate("D")` (not `.date()`) so DuckDB pushes date-range filters directly into `DUCKLAKE_SCAN`.
