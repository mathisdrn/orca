# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.8.4] - 2026-12-09

### Added
- Added reusable Ibis entity helpers (`extract_domain`, `classify_story`) and enriched `marts.stories` (`domain`, `story_type`, `hn_url`) and `marts.comments` (non-null boolean `is_top_level`) in `transformation/models/marts.py` with inline `doc(...)` descriptions.
- Added `in_utc_date_range()` and `_mart_dims()` in `analytics/model.py` to push half-open UTC timestamp filters directly into `DUCKLAKE_SCAN`, inherit pass-through column descriptions from `marts`, and attach selective domain descriptions on BSL measures/dimensions.
- Added `day_of_week_index` (`0=Mon..6=Sun`) on BSL semantic tables and `Set` (`union` / `intersect` / `difference`) column documentation inheritance plus whole-day `DATE` `lookback` validation in `transformation/engine/compiler.py`.

### Changed
- Replaced raw SQL check and watermark string interpolation in `transformation/engine/executor.py` and `transformation/engine/sql.py` with typed Ibis expressions (`uniqueness_expr`), short-circuited empty incoming delta batches and unchanged `COMMENT ON` metadata so 0-row deltas create zero DuckLake snapshots, pre-parsed SQL once per model in `_extract_column_lineage`, and replaced private `duckdb_compiler.to_sqlglot` calls with public `ibis.to_sql` + `sqlglot.parse_one`.
- Standardized BSL measures in `analytics/model.py` on null-safe `.fill_null(0.0)` and `0–100` percentage scales with native `DATE` `day` / `week` dimensions, added explicit `altair>=6.0.0`, and streamlined `analytics/dashboard.py` (`1,101` → `~680` lines) by replacing hand-crafted Vega-Lite JSON with `altair`, removing `.to_untagged().mutate(...)` and `.rename(...)` boilerplate, and adding `_num` / `_pct` / `_bar` / `_table` helpers while preserving zero-filled date/hour/weekday spines.

### Fixed
- Enforced `SET TimeZone = 'UTC'` across DuckDB sessions (`orchestration/resources.py`, `transformation/engine/compiler.py`, `transformation/engine/executor.py`, and `tests/conftest.py`) and normalized timezone-aware `datetime` partition bounds to UTC dates so temporal Ibis expressions evaluate identically across local timezones and CI.

## [0.8.3] - 2026-12-04

### Added
- Added `validate_semantic_models()` in `analytics/model.py` and wired it into `orchestration/definitions.py` (when `boring-semantic-layer` is installed) so `dg check defs` and `pytest` dry-run all grouped and ungrouped BSL dimensions and measures against `marts.stories` and `marts.comments`.
- Added `tests/test_analytics.py` covering offline BSL contract validation, missing/incompatible mart column detection, and end-to-end Streamlit `AppTest` dashboard execution over in-memory DuckDB tables.
- Added `test_top_level_definitions_resolves_all_assets` in `tests/test_orchestration.py`.

### Changed
- Refactored `analytics/model.py` to export top-level unbound BSL semantic tables (`stories`, `comments`) via `build_semantic_models(...)` over `transformation.models.marts`, with thread-safe `get_connection()` / `execute_polars()` guarded by `_DB_LOCK` (`threading.RLock()`).
- Streamlined `analytics/dashboard.py` to run BSL queries inline next to each UI section through a SQL+connection-keyed `@st.cache_data` helper.
- Updated `transformation/engine/compiler.py` (`get_models(*modules)`) to extract `ModelDefinition` attributes directly from passed modules so definitions remain intact after `reset_registry()` in tests.
- Added `dlt[ducklake]>=1.29.0` to `analytics/requirements.txt`, bumped `streamlit>=1.68.0` in `pyproject.toml`, and updated `README.md` and `analytics/AGENTS.md`.

## [0.8.2] - 2026-12-03

### Added
- Configured `ty` (`>=1.0.0`) Python type checking in `pyproject.toml` and `AGENTS.md`.
- Added `server.maxCacheDataSize = "256mb"` in `analytics/.streamlit/config.toml` to bound in-memory `@st.cache_data` usage.

### Changed
- Upgraded dependencies (`dlt` `v1.33.0`, `dagster` `v1.13.31`, `polars` `v2.2.0`, `pyarrow` `v26.0.1`, `streamlit` `v1.68.0`, `marimo` `v0.26.0`, `ruff` `v0.17.6`, `ty` `v1.1.0`), synced agent skills, and resolved `ty` static type-checking annotations across `transformation/`, `orchestration/`, `analytics/`, and `tests/`.

## [0.8.1] - 2026-11-29

### Added
- Added inline `doc(expr, "...")` helper in `transformation/engine/compiler.py` for attaching column descriptions directly inside `.select()`, `.mutate()`, and `.aggregate()`, plus automatic pass-through column description inheritance from `dlt` sources and upstream `@model`s (and default descriptions for SCD2 metadata columns).
- Added column `"description"` metadata to `columns_schema` in `ingestion/hackernews.py`, and surfaced `dagster/column_schema` on `raw/items` in `CustomDagsterDltTranslator` (`orchestration/assets.py`).

### Changed
- Refactored `transformation/models/marts.py` (`stories` and `comments`) to use inline `doc(...)` and inherited `dlt` column descriptions instead of repeating `columns={...}` on `@model`.
- Documented `doc(...)` + upstream inheritance as the main pattern in `transformation/AGENTS.md`, updated `README.md`, and bumped `pyproject.toml` to `0.8.1`.
- Updated `README.md` architecture and lakehouse execution diagram links to reflect the current stack (`Ibis`, `Boring Semantic Layer`, `marimo`, `AI agents`, and weekly execution).

## [0.8.0] - 2026-11-27

### Added
- Added `transformation/engine/sql.py` with programmatic `sqlglot` AST builders (`ALTER TABLE ADD COLUMN`, `MERGE INTO`, `DELETE + INSERT`, and two-step `SCD2`) using explicit column lists and `DuckDBType.from_ibis` schema evolution.
- Expanded `transformation/engine/compiler.py` and `transformation/engine/executor.py` (`@model` and `materialize_model`) with `materialized="incremental"` (`merge` / `delete_insert`, `incremental_key`, `lookback`), `materialized="scd2"` (`changes` / `snapshot`, `tracked_columns`, `valid_from_col`), `primary_key` (single or composite), `temp.main._orca_stage` batch staging, deterministic `code_version`, and pre-commit check rollback (`rolled_back`).
- Split `orchestration/` into `resources.py` (`DuckLakeResource`), `assets.py` (`hackernews_assets`, `ModelRunConfig(full_refresh: bool = False)`, `build_model_asset` with `code_version`, `rows_affected`, `TableColumnConstraints`, partition range support, and `output_required=False`), and `definitions.py`.
- Added local integration test suite in `tests/conftest.py`, `tests/test_transformation.py`, and `tests/test_orchestration.py` (`pytest` in `dev` dependency group).

### Changed
- Moved model definitions to `transformation/models/sources.py` and `transformation/models/marts.py` (declaring `primary_key="story_id"` and `primary_key="comment_id"`).
- Added `ducklake_merge_adjacent_files` and `ducklake_rewrite_data_files` compaction calls to `storage/clean_ducklake.sql`.
- Updated `pyproject.toml` (`version = "0.8.0"`), `AGENTS.md`, `transformation/AGENTS.md`, `orchestration/AGENTS.md`, and `README.md`.

## [0.7.1] - 2026-11-27

### Changed
- Redirected `/`, `/orchestration`, and `/orchestration/` to `/orchestration/asset-groups` in `deployment/cloudflare_worker.js` instead of Dagster's default `/overview/activity/timeline?groupBy=automation`.
- Added edge `HTMLRewriter` script injection in `deployment/cloudflare_worker.js` to query Dagster's GraphQL `assetNodes` once per browser tab session and dynamically expand all asset groups in `localStorage` without hardcoding group names in the URL.
- Updated `deployment/coldstart_loader.html` to poll `/orchestration/server_info` and preserve `/orchestration/asset-groups` and deep links across cold-start wakeups.
- Updated `deployment/README.md`, `deployment/AGENTS.md`, and bumped `pyproject.toml` to `0.7.1`.

## [0.7.0] - 2026-11-24

### Added
- Replaced `dbt` transformations with a lightweight, typed Python/Ibis transformation layer (`transformation/engine.py`, `transformation/sources.py`, `transformation/marts.py`) exposing `register_dlt_source`, `@model`, `materialize_model`, `:memory:` DuckDB DDL dry-run verification, and `sqlglot` column-level lineage.
- Added `DuckLakeResource` and thin `build_model_asset` wiring in `orchestration/definitions.py` to execute `materialize_model` against DuckLake, persist `COMMENT ON VIEW`/`TABLE`/`COLUMN` metadata, and run blocking `not_null` / `unique` `@dg.asset` checks in a single DuckDB scan.

### Changed
- Updated `.github/workflows/warehouse_execution.yml` to run `uv run dg check defs` instead of `dbt compile`, and simplified `deployment/Dockerfile.dagster` by removing the `dbt compile` pre-build step.
- Updated `pyproject.toml` (`version = "0.7.0"`), `README.md`, `AGENTS.md`, `transformation/AGENTS.md`, `deployment/README.md`, `deployment/AGENTS.md`, `.env.example`, `.gitignore`, `.vscode/extensions.json`, and `analytics/dashboard.py`.

### Removed
- Removed `dbt-duckdb`, `dagster-dbt`, the `dbt-docs` dependency group, and the `transformation/` dbt project files (`dbt_project.yml`, `profiles.yml`, `.sqlfluff`, `macros/`, `models/`).
- Removed `.github/workflows/publish_dbt_docs.yml`, the `/transformation/*` Cloudflare Worker proxy route, the GitHub Pages deployment + `github-pages` environment, and dbt agent skills (`using-dbt-for-analytics-engineering`, `troubleshooting-dbt-job-errors`).
- Removed `__init__.py` markers across `analytics/`, `ingestion/`, `orchestration/`, and `transformation/` in favor of PEP 420 namespace packages.

## [0.6.0] - 2026-11-24

### Changed
- Flattened the Streamlit dashboard into `analytics/dashboard.py` with `analytics/.streamlit/config.toml` and minimal `analytics/requirements.txt` (`sqlglot<29`) for Streamlit Community Cloud.
- Configured DuckLake `ZSTD` (level 9) + Parquet v2 compression, replaced raw HTML `text` and duplicated `story_title`/`story_url` on comments with `text_length`, and pruned historical `storage/` blobs from Git history — shrinking `storage/` from 406 MB to 46 MB (~89% reduction).

## [0.5.0] - 2026-11-19

### Added
- Added `comments` semantic model in `analytics/model.py` (with `is_top_level`, `comment_length`, temporal seasonality dimensions, and `comment_share` / `top_level_rate` / `avg_comment_length` / `median_comment_length` / `top_level_comment_count` measures) joined to `stories` via `join_one(stories, on="story_id")`.
- Added `.streamlit/config.toml` configuring the minimalist editorial light theme (`#FFFFFF` canvas, `#F7F7F5` stone surface, `#18181B` ink, `#D95D1E` terracotta primary accent) and disabling usage stats collection.

### Changed
- Redesigned `analytics/dashboard/app.py` into a minimalist interactive dashboard powered by both `stories` and `comments` semantic models, featuring parameter-scoped `@st.cache_data` queries, a full-width dual-axis 7-day rolling stories/comments trend paired with weekday average story and point bar charts, full-width format and breakout story tables with clickable HackerNews links, nested reply depth analysis, and localized number formatting.
- Aligned `deployment/coldstart_loader.html` and `deployment/cloudflare_worker.js` to the minimalist editorial light theme (`#FFFFFF`, `#F7F7F5`, `#18181B`, `#D95D1E`).
- Enriched the `stories` semantic model in `analytics/model.py` with `story_type` (`ibis.cases`), URL `domain`, `is_discussed`/`is_traction` dimensions, temporal seasonality dimensions (`week`, `hour_of_day`, `day_of_week`), and `median_score` / `discussion_rate` / `traction_rate` / `active_days` / `avg_daily_stories` / `avg_daily_score` / `comments_per_point` / `story_share` measures with `.nullif(0)` denominator guards.
- Constrained `sqlglot<29` in `pyproject.toml` for `ibis-framework` 11.x compatibility with BSL `_.all()` measures on DuckDB and `sqlglot[rs]`.
- Upgraded `boring-semantic-layer` to `>=0.3.19` and simplified `analytics/model.py` so `link_story_count` and `show_ask_count` measures reference derived dimensions (`is_link`, `is_show_ask`) directly.
- Updated Duck-UI remote query URL in `README.md` to `duckui.com` with `DATA_PATH` and `OVERRIDE_DATA_PATH true` for DuckLake remote querying.
- Updated agent skills and cleaned up configurations, workflows, and documentation across ingestion, transformation, orchestration, analytics, and deployment.

### Fixed
- Guarded `_.story_id.isnull()` in `stories.story_type` so unmatched left-joined comments on pre-window stories or polls are no longer misclassified as `Self-Post` comments.
- Hardened domain extraction regex in `analytics/model.py` (`[^/?#:]+`) to strip query strings, fragments, and ports on root URLs.
- Fixed `None` KPI/narrative formatting crashes on null `comment_count`/`text` slices, added startup guards for empty/single-day warehouses, aligned 7-day rolling averages and weekday averages to calendar dates with complete 24-hour/7-weekday scaffolding, and added thread-safe locking with cache TTL for concurrent Streamlit sessions.

## [0.4.0] - 2026-10-25

### Added
- Implemented Python-native semantic model (`stories`) in `analytics/model.py` using `boring-semantic-layer` (`>=0.3.18`) and `ibis-framework[duckdb]` (`>=11.0.0`).
- Installed official Boring Semantic Layer agent skills (`bsl-model-builder` and `bsl-query-expert`).

### Changed
- Refactored Streamlit dashboard (`analytics/dashboard/app.py`) to query the BSL `stories` semantic model directly and use native Streamlit charts (`st.area_chart`, `st.bar_chart`).
- Simplified `deployment/Dockerfile.dagster` into a single-stage pure-Python 3.13 build and removed Node.js / `@malloydata/cli` steps from `.github/workflows/warehouse_execution.yml`.

### Removed
- Removed Malloy semantic layer files (`analytics/model.malloy`, `analytics/malloy-config.json`, `analytics/malloy_manifest.json`, `analytics/build_manifest.py`), `dagster-malloy`, `dagster-duckdb`, `altair`, and Malloy agent skills.

## [0.3.6] - 2026-10-21

### Changed
- Pinned `duckdb` and `duckdb-cli` to `<2` (`duckdb>=1.4.2,<2`, `duckdb-cli>=1.5.0,<2`) in core and deployment groups to ensure stability against day-zero DuckDB 2.0.0 regressions.
- Upgraded Polars to `v2.0.0`, PyArrow to `v26.0.0`, dlt to `v1.31.0`, Dagster to `v1.13.26`, Streamlit to `v1.66.1`, and Ruff to `v0.17.1`.
- Upgraded dbt core ecosystem (`dbt-core 1.12.6`).
- Simplified Ruff lint configuration in `pyproject.toml` by relying on Ruff's curated default rule set (413 rules) and keeping domain-specific data engineering extensions (`A`, `ICN`, `NPY`, `PD`, `SLF`, `T20`).

## [0.3.5] - 2026-09-15

### Added
- Added `/robots.txt` endpoint in Cloudflare Worker to prevent web crawlers from indexing serverless orchestration and docs backends.
- Added edge filtering for aggressive commercial scrapers and SEO bots (`AhrefsBot`, `SemrushBot`, etc.) with HTTP 403.
- Implemented edge caching (`Cache-Control: immutable`) for Next.js static assets in Cloudflare Worker to eliminate container wakeups and preserve GCP free egress quotas.

### Changed
- Updated Google Cloud billing spend cap / budget envelope from 1 € to 10 € to align with Cloud Run's gross catalog free tier envelope and prevent premature service suspensions.
- Documented gross billing vs net free tier considerations, anti-bot safeguards, and edge caching in `deployment/README.md` and `deployment/AGENTS.md`.

### Removed
- Removed `skip-worktree` recommendation from `README.md` to prevent merge and pull conflicts when pulling upstream warehouse updates.

## [0.3.4] - 2026-08-18

### Changed
- Configured explicit relative `pipelines_dir` for `dlt` inside `ingestion/.dlt/` (`ingestion/.dlt/pipelines/`) to ensure portable, isolated pipeline working directories and prevent polluting the user's home directory.
- Confirmed `.gitignore` rules for `dlt` pipeline cache and metadata.

## [0.3.3] - 2026-08-17

### Changed
- Structured core data warehouse dependencies in `pyproject.toml` grouped by architectural layer (Ingestion, Transformation, Orchestration, Storage, Analytics) and introduced isolated sub-groups for specialized targets (`deployment`, `dbt-docs`, `dev`).
- Replaced `dlt[duckdb,hub]` with `dlt[ducklake]`, dropped unused `plotly`, and made `pyarrow>=22.0.0` an explicit core dependency.
- Decoupled deployment and CI targets to install only required packages (`deployment` in Docker, `dbt-docs` in GitHub Pages build, and `--no-dev` in data warehouse execution).

### Fixed
- Fixed scheduled data warehouse execution failure in GitHub Actions caused by missing `pyarrow` during `dlt` data normalization/parquet writing and missing `duckdb-cli` during DuckLake cleanup.
- Updated `warehouse_execution.yml` workflow Node.js version from 20 to 22.

## [0.3.2] - 2026-08-15

### Added
- Documented fully qualified table naming best practices in `analytics/AGENTS.md`.

### Changed
- Upgraded `dagster-malloy` to `v0.2.7` with improved dialect resolution, clean database engine kind badges (`duckdb`), and enriched source/schema lineage metadata.
- Refactored Malloy model sources in `analytics/model.malloy` to use fully qualified table names (`marts.stories`, `marts.comments`).
- Simplified `orchestration/definitions.py` by removing `CustomMalloyTranslator` and relying on native multi-part asset lineage resolution.

## [0.3.1] - 2026-08-15

### Changed
- Standardized and uniformized all public domain routes on `orca-datawarehouse.dev` to strict singular paths (`/orchestration/`, `/transformation/`, `/dashboard/`).
- Updated Cloudflare Worker router to strictly match singular routes and updated dashboard route to `/dashboard/`.

### Fixed
- Corrected route references and typos in deployment documentation.

## [0.3.0] - 2026-08-13

### Added
- Native pre-compiled AST manifest (`malloy_manifest.json`) support in `dagster-malloy` eliminating Node.js runtime dependency in production container.
- Automatic AST manifest refresh on modification (`prepare_malloy_if_stale`) and warehouse-native CTAS materializations for Malloy assets.
- Image lifecycle policy and artifact retention rules in Cloud Run deployment workflow.
- Updated agent skills (`find-skills`, `skill-creator`, `motherduck-duckdb-sql`, `motherduck-load-data`, `motherduck-model-data`).

### Changed
- Upgraded core dependencies: `dagster` to `1.12.14`, `dagster-malloy` to `0.2.3`, `dlt` to `1.29.0`, `duckdb` to `1.4.2`, and `ruff` to `0.8.0`.
- Slimmed production Dagster container (`deployment/Dockerfile.dagster`) by separating deployment core dependencies from analytics tools.
- Increased live data polling rate and optimized container startup/cold-start loading scripts.

### Fixed
- Duplicate script tag causing timer freeze in cold-start loading screen.
- Resolved Malloy manifest extension configuration issues.

## [0.2.0] - 2026-08-09

### Added
- Integration of Malloy semantic assets into Dagster orchestration graph using custom asset translator.
- Cloud Run serverless deployment infrastructure for Dagster UI with OIDC authentication, ProxyGuard header protection, and fast cold-start loading page.
- Custom domain routing (`orca-datawarehouse.dev` and `www.orca-datawarehouse.dev`) via Cloudflare Worker proxy.
- Partition-based HackerNews data ingestion pipelines in `dlt`.

### Changed
- Refactored `dbt` project configurations and updated DuckLake catalog cleanup script (`storage/clean_ducklake.py`).
- Configured Streamlit dashboard iframe embedding on `/dashboards/`.

## [0.1.0] - 2026-07-12

### Added
- Initial release of Orca data warehouse as-code.
- HackerNews ingestion pipeline fetching stories, comments, and user profiles from Algolia REST API via `dlt`.
- Data transformation pipeline with `dbt` producing staged models and `marts` analytical views.
- DuckDB analytical database engine using `DuckLake` lakehouse catalog format and Parquet storage.
- Pipeline orchestration and observability using Dagster.
- Malloy semantic modeling layer and Streamlit analytics dashboard.
- GitHub Actions workflow for weekly automated warehouse execution.