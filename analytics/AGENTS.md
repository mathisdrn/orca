# AGENTS.md - analytics/

This directory contains semantic models and reporting for the Orca data warehouse.

- `analytics/model.py` exports top-level unbound BSL semantic tables `stories` and `comments` built directly on `transformation.models.marts` (`build_semantic_models(marts.stories.table, marts.comments.table)`), `in_utc_date_range()` for half-open UTC timestamp filtering (`DUCKLAKE_SCAN` pushdown while keeping `day=_.created_at.date()` as a native `DATE`), `get_connection()` / `execute_polars()` guarded by `_DB_LOCK` (`threading.RLock()`), and `validate_semantic_models()` (dry-running all grouped and ungrouped dimensions/measures via `ibis.duckdb.connect()` during `dg check defs` and `pytest`).
- Pass-through BSL dimensions inherit descriptions automatically from `marts` via `_mart_dims()`; explicit `Dimension` / `Measure` descriptions are added selectively for non-obvious domain metrics (`is_traction`, rates, shares, and ratios), and percentage measures are standardized on a null-safe `0–100` scale.
- `analytics/dashboard.py` runs BSL queries inline right next to each UI section via a single SQL+connection-keyed `@st.cache_data` helper (`_execute_query` / `_run_polars`), indexing weekdays numerically via `day_of_week_index` (`0=Mon..6=Sun`).
- Keep `analytics/` free of `dagster` and `marimo` imports; `analytics/requirements.txt` includes `dlt[ducklake]` (for `transformation.models.sources` schema definitions) so Streamlit Community Cloud remains minimal.
