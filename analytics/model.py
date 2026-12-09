import datetime as dt
import functools
import threading
from pathlib import Path
from typing import Any

import duckdb
import ibis
import polars as pl
from boring_semantic_layer import Dimension, Measure, SemanticTable, to_semantic_table
from ibis import _
from ibis.backends.duckdb import Backend as DuckDBBackend
from ibis.expr import operations as ops

from transformation.engine.compiler import ModelDefinition
from transformation.models import marts

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "storage" / "orca.ducklake"
FILES_DIR = PROJECT_ROOT / "storage" / "orca.ducklake.files"

_DB_LOCK = threading.RLock()


def _to_utc_date(value: dt.date | dt.datetime) -> dt.date:
    """Normalize a date or datetime bound into a UTC calendar date."""
    if isinstance(value, dt.datetime):
        return (
            value.astimezone(dt.UTC).date()
            if value.tzinfo is not None
            else value.date()
        )
    return value


def in_utc_date_range(
    ts: Any,
    start_date: dt.date,
    end_date: dt.date,
) -> Any:
    """Build a half-open UTC timestamp predicate [start_date, end_date + 1 day) for DuckLake scan pushdown."""
    start_d = _to_utc_date(start_date)
    end_d = _to_utc_date(end_date)
    start_ts = dt.datetime.combine(start_d, dt.time.min, tzinfo=dt.UTC)
    end_ts = dt.datetime.combine(
        end_d + dt.timedelta(days=1), dt.time.min, tzinfo=dt.UTC
    )
    return (ts >= start_ts) & (ts < end_ts)


def _mart_dims(mart_def: ModelDefinition, *cols: str) -> dict[str, Dimension]:
    """Bind pass-through mart columns as BSL dimensions inheriting mart descriptions."""
    return {
        col: Dimension(
            expr=getattr(_, col),
            description=mart_def.columns.get(col),
        )
        for col in cols
    }


def build_semantic_models(
    stories_tbl: ibis.Table,
    comments_tbl: ibis.Table,
) -> tuple[SemanticTable, SemanticTable]:
    """Build the stories and comments BSL semantic tables over any Ibis table inputs."""
    stories = (
        to_semantic_table(
            stories_tbl,
            name="stories",
            description=marts.stories.description,
        )
        .with_dimensions(
            **_mart_dims(
                marts.stories,
                "story_id",
                "author",
                "created_at",
                "title",
                "url",
                "domain",
                "story_type",
                "hn_url",
            ),
            day=_.created_at.date(),
            week=_.created_at.truncate("W").date(),
            hour_of_day=_.created_at.hour(),
            day_of_week_index=_.created_at.day_of_week.index(),
            day_of_week=_.created_at.day_of_week.full_name(),
            is_discussed=_.comment_count > 0,
            is_traction=Dimension(
                expr=_.score >= 10,
                description="Whether the story reached at least 10 points.",
            ),
        )
        .with_measures(
            story_count=_.count(),
            unique_author_count=_.author.nunique(),
            total_score=_.score.sum().fill_null(0),
            avg_score=_.score.mean().fill_null(0.0),
            median_score=_.score.median().fill_null(0.0),
            max_score=_.score.max().fill_null(0),
            total_comments=_.comment_count.sum().fill_null(0),
            avg_comments=_.comment_count.mean().fill_null(0.0),
            comments_per_point=Measure(
                expr=(_.total_comments / _.total_score.nullif(0)).fill_null(0.0),
                description="Total story comments divided by total score (debate intensity).",
            ),
            story_share=Measure(
                expr=(_.story_count / _.all(_.story_count).nullif(0) * 100).fill_null(
                    0.0
                ),
                description="Percentage share of stories out of all matching stories (0–100).",
            ),
            discussed_story_count=_.is_discussed.sum().fill_null(0),
            discussion_rate=Measure(
                expr=(
                    _.discussed_story_count / _.story_count.nullif(0) * 100
                ).fill_null(0.0),
                description="Percentage of stories with at least one comment (0–100).",
            ),
            traction_story_count=_.is_traction.sum().fill_null(0),
            traction_rate=Measure(
                expr=(_.traction_story_count / _.story_count.nullif(0) * 100).fill_null(
                    0.0
                ),
                description="Percentage of stories reaching at least 10 points (0–100).",
            ),
            min_created_at=_.created_at.min(),
            max_created_at=_.created_at.max(),
        )
    )

    comments = (
        to_semantic_table(
            comments_tbl,
            name="comments",
            description=marts.comments.description,
        )
        .with_dimensions(
            **_mart_dims(
                marts.comments,
                "comment_id",
                "author",
                "created_at",
                "parent_id",
                "story_id",
                "is_top_level",
            ),
            day=_.created_at.date(),
            week=_.created_at.truncate("W").date(),
            hour_of_day=_.created_at.hour(),
            day_of_week_index=_.created_at.day_of_week.index(),
            day_of_week=_.created_at.day_of_week.full_name(),
        )
        .with_measures(
            comment_count=_.count(),
            unique_author_count=_.author.nunique(),
            top_level_comment_count=_.is_top_level.sum().fill_null(0),
            nested_comment_count=(~_.is_top_level).sum().fill_null(0),
            top_level_rate=Measure(
                expr=(
                    _.top_level_comment_count / _.comment_count.nullif(0) * 100
                ).fill_null(0.0),
                description="Percentage of comments replying directly to the root story (0–100).",
            ),
            nested_rate=Measure(
                expr=(
                    _.nested_comment_count / _.comment_count.nullif(0) * 100
                ).fill_null(0.0),
                description="Percentage of comments replying to another comment (0–100).",
            ),
            avg_comment_length=_.text_length.mean().fill_null(0.0),
            median_comment_length=_.text_length.median().fill_null(0.0),
            comment_share=Measure(
                expr=(
                    _.comment_count / _.all(_.comment_count).nullif(0) * 100
                ).fill_null(0.0),
                description="Percentage share of comments out of all matching comments (0–100).",
            ),
            min_created_at=_.created_at.min(),
            max_created_at=_.created_at.max(),
        )
        .join_one(stories, on="story_id")
    )

    return stories, comments


stories, comments = build_semantic_models(marts.stories.table, marts.comments.table)


@functools.cache
def _open_connection(
    db_path: Path = DB_PATH,
    files_dir: Path = FILES_DIR,
) -> DuckDBBackend:
    escaped_db = db_path.as_posix().replace("'", "''")
    escaped_files = files_dir.as_posix().replace("'", "''")
    con = duckdb.connect()
    try:
        con.execute(
            f"ATTACH 'ducklake:{escaped_db}' AS orca "
            f"(DATA_PATH '{escaped_files}/', OVERRIDE_DATA_PATH true, READ_ONLY); "
            "USE orca;"
        )
    except Exception:
        con.close()
        raise
    return ibis.duckdb.from_connection(con)


def get_connection(
    db_path: Path = DB_PATH,
    files_dir: Path = FILES_DIR,
) -> DuckDBBackend:
    """Return the shared read-only DuckLake Ibis backend (thread-safe on cold start)."""
    with _DB_LOCK:
        return _open_connection(db_path, files_dir)


def execute_polars(expr: ibis.Table | SemanticTable) -> pl.DataFrame:
    """Execute an Ibis or BSL table expression against DuckLake under the shared module lock."""
    table_expr = expr.to_untagged() if isinstance(expr, SemanticTable) else expr
    with _DB_LOCK:
        return get_connection().to_polars(table_expr)


def validate_semantic_models(
    stories_tbl: ibis.Table | None = None,
    comments_tbl: ibis.Table | None = None,
) -> dict[str, ibis.Schema]:
    """Compile and dry-run all BSL dimensions and measures in an in-memory Ibis DuckDB backend."""
    use_default_models = stories_tbl is None and comments_tbl is None
    s_tbl = stories_tbl if stories_tbl is not None else marts.stories.table
    c_tbl = comments_tbl if comments_tbl is not None else marts.comments.table

    con = ibis.duckdb.connect()
    try:
        attached_catalogs: set[str] = set()
        created_dbs: set[str] = set()
        for tbl in (s_tbl, c_tbl):
            op = tbl.op()
            if not isinstance(op, (ops.UnboundTable, ops.DatabaseTable)):
                raise TypeError(
                    f"Expected an UnboundTable or DatabaseTable, got {type(op).__name__}."
                )
            if not tbl.schema():
                raise ValueError(f"Table '{op.name}' has no columns to validate.")
            cat = op.namespace.catalog
            db = op.namespace.database or "main"
            if cat and cat not in attached_catalogs:
                escaped_cat = cat.replace('"', '""')
                con.raw_sql(f"ATTACH ':memory:' AS \"{escaped_cat}\"")
                attached_catalogs.add(cat)
            db_target = f"{cat}.{db}" if cat else db
            if db != "main" and db_target not in created_dbs:
                con.create_database(db_target)
                created_dbs.add(db_target)
            con.create_table(
                op.name, schema=tbl.schema(), database=db_target, overwrite=True
            )

        stories_sem, comments_sem = (
            (stories, comments)
            if use_default_models
            else build_semantic_models(s_tbl, c_tbl)
        )

        schemas: dict[str, ibis.Schema] = {}
        for name, sem in (("stories", stories_sem), ("comments", comments_sem)):
            dims = list(sem.get_dimensions())
            all_measures = [*sem.get_measures(), *sem.get_calculated_measures()]
            own_measures = [
                m for m in all_measures if "." not in m or m.startswith(f"{name}.")
            ]
            grouped = sem.group_by(*dims).aggregate(*own_measures).to_untagged()
            ungrouped = sem.aggregate(*own_measures).to_untagged()
            con.to_pyarrow(grouped.limit(0))
            con.to_pyarrow(ungrouped.limit(0))
            schemas[name] = grouped.schema()
        return schemas
    finally:
        con.disconnect()
