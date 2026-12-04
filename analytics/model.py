import functools
import threading
from pathlib import Path

import duckdb
import ibis
import polars as pl
from boring_semantic_layer import SemanticTable, to_semantic_table
from ibis import _
from ibis.backends.duckdb import Backend as DuckDBBackend
from ibis.expr import operations as ops

from transformation.models import marts

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "storage" / "orca.ducklake"
FILES_DIR = PROJECT_ROOT / "storage" / "orca.ducklake.files"

_DB_LOCK = threading.RLock()


def build_semantic_models(
    stories_tbl: ibis.Table,
    comments_tbl: ibis.Table,
) -> tuple[SemanticTable, SemanticTable]:
    """Build the stories and comments BSL semantic tables over any Ibis table inputs."""
    stories = (
        to_semantic_table(stories_tbl, name="stories")
        .with_dimensions(
            story_id=_.story_id,
            author=_.author,
            created_at=_.created_at,
            day=_.created_at.truncate("D"),
            week=_.created_at.truncate("W"),
            hour_of_day=_.created_at.hour(),
            day_of_week=_.created_at.day_of_week.full_name(),
            title=_.title,
            url=_.url,
            domain=_.url
            .lower()
            .re_extract(r"https?://(?:www\.)?([^/?#:]+)", 1)
            .nullif(""),
            is_discussed=_.comment_count > 0,
            is_traction=_.score >= 10,
            story_type=ibis.cases(
                (_.story_id.isnull(), None),
                (_.title.startswith("Show HN:"), "Show HN"),
                (_.title.startswith("Ask HN:"), "Ask HN"),
                (_.title.startswith("Tell HN:"), "Tell HN"),
                (_.title.startswith("Launch HN:"), "Launch HN"),
                (_.url.isnull(), "Self-Post"),
                else_="Link",
            ),
        )
        .with_measures(
            story_count=_.count(),
            unique_author_count=_.author.nunique(),
            total_score=_.score.sum().fill_null(0),
            avg_score=_.score.mean(),
            median_score=_.score.median(),
            max_score=_.score.max(),
            total_comments=_.comment_count.sum().fill_null(0),
            avg_comments=_.comment_count.mean(),
            comments_per_point=_.total_comments / _.total_score.nullif(0),
            story_share=_.story_count / _.all(_.story_count),
            discussed_story_count=_.is_discussed.sum().fill_null(0),
            discussion_rate=_.discussed_story_count / _.story_count.nullif(0),
            traction_story_count=_.is_traction.sum().fill_null(0),
            traction_rate=_.traction_story_count / _.story_count.nullif(0),
            min_created_at=_.created_at.min(),
            max_created_at=_.created_at.max(),
        )
    )

    comments = (
        to_semantic_table(comments_tbl, name="comments")
        .with_dimensions(
            comment_id=_.comment_id,
            author=_.author,
            created_at=_.created_at,
            day=_.created_at.truncate("D"),
            week=_.created_at.truncate("W"),
            hour_of_day=_.created_at.hour(),
            day_of_week=_.created_at.day_of_week.full_name(),
            parent_id=_.parent_id,
            story_id=_.story_id,
            is_top_level=_.parent_id == _.story_id,
        )
        .with_measures(
            comment_count=_.count(),
            unique_author_count=_.author.nunique(),
            top_level_comment_count=(_.parent_id == _.story_id).sum().fill_null(0),
            nested_comment_count=(_.parent_id != _.story_id).sum().fill_null(0),
            top_level_rate=_.top_level_comment_count / _.comment_count.nullif(0),
            nested_rate=_.nested_comment_count / _.comment_count.nullif(0),
            avg_comment_length=_.text_length.mean(),
            median_comment_length=_.text_length.median(),
            comment_share=_.comment_count / _.all(_.comment_count),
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


def execute_polars(expr: ibis.Table) -> pl.DataFrame:
    """Execute an Ibis table expression against DuckLake under the shared module lock."""
    with _DB_LOCK:
        return get_connection().to_polars(expr)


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
