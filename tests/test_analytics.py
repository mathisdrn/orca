from pathlib import Path

import duckdb
import ibis
import pytest
import streamlit as st
from ibis.common.exceptions import IbisTypeError
from ibis.expr import datatypes as dt_types
from streamlit.testing.v1 import AppTest

from analytics.model import comments, execute_polars, stories, validate_semantic_models
from transformation.engine.executor import materialize_model
from transformation.models import marts


def test_semantic_models_offline_contract() -> None:
    """All BSL dimensions, measures, and selective descriptions compile against marts schemas."""
    schemas = validate_semantic_models()

    assert set(schemas) == {"stories", "comments"}
    assert "story_share" in schemas["stories"]
    assert schemas["stories"]["day"].is_date()
    assert schemas["stories"]["day_of_week_index"].is_integer()
    assert "comments.comment_share" in schemas["comments"]
    assert "comments.nested_rate" in schemas["comments"]
    assert "stories.story_type" in schemas["comments"]

    assert stories.description == marts.stories.description
    assert marts.comments.description in (comments.description or "")
    assert marts.stories.description in (comments.description or "")

    story_dims = stories.get_dimensions()
    assert story_dims["story_id"].description == marts.stories.columns["story_id"]
    assert story_dims["domain"].description == marts.stories.columns["domain"]
    assert story_dims["day"].description is None

    story_measures = stories.get_measures()
    story_calc = stories.get_calculated_measures()
    assert story_measures["story_count"].description is None
    assert story_calc["discussion_rate"].description is not None


def test_semantic_models_reject_missing_or_incompatible_mart_columns() -> None:
    """Dropping or incompatibly retyping upstream mart columns fails contract validation."""
    stories_missing_col = ibis.table(
        ibis.schema({
            name: dtype
            for name, dtype in marts.stories.ibis_schema.items()
            if name != "comment_count"
        }),
        name="stories",
        database="marts",
    )
    with pytest.raises(AttributeError):
        validate_semantic_models(stories_missing_col, marts.comments.table)

    comments_missing_col = ibis.table(
        ibis.schema({
            name: dtype
            for name, dtype in marts.comments.ibis_schema.items()
            if name != "is_top_level"
        }),
        name="comments",
        database="marts",
    )
    with pytest.raises(AttributeError):
        validate_semantic_models(marts.stories.table, comments_missing_col)

    stories_bad_type = ibis.table(
        ibis.schema({
            name: (dt_types.String() if name == "score" else dtype)
            for name, dtype in marts.stories.ibis_schema.items()
        }),
        name="stories",
        database="marts",
    )
    with pytest.raises(IbisTypeError):
        validate_semantic_models(stories_bad_type, marts.comments.table)


def test_dashboard_executes_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    """Render analytics/dashboard.py end-to-end over materialized marts views in DuckDB."""
    st.cache_data.clear()
    con = duckdb.connect()
    try:
        con.execute("CREATE SCHEMA raw")
        con.execute(
            """
            CREATE TABLE raw.items (
                item_id BIGINT,
                author VARCHAR,
                created_at TIMESTAMPTZ,
                parent_id BIGINT,
                text_length BIGINT,
                story_id BIGINT,
                score BIGINT,
                comment_count BIGINT,
                title VARCHAR,
                url VARCHAR,
                type VARCHAR
            );
            INSERT INTO raw.items VALUES
                (1, 'alice', TIMESTAMPTZ '2026-07-01 10:00:00+00', NULL, NULL, NULL, 20, 2, 'Show HN: Orca', NULL, 'story'),
                (2, 'bob', TIMESTAMPTZ '2026-07-02 12:00:00+00', NULL, NULL, NULL, 5, 1, 'DuckDB release', 'https://WWW.DuckDB.org/post', 'story'),
                (10, 'carol', TIMESTAMPTZ '2026-07-01 11:00:00+00', 1, 100, 1, NULL, NULL, NULL, NULL, 'comment'),
                (11, 'carol', TIMESTAMPTZ '2026-07-01 12:00:00+00', 10, 200, 1, NULL, NULL, NULL, NULL, 'comment'),
                (12, 'dave', TIMESTAMPTZ '2026-07-02 13:00:00+00', 2, 50, 2, NULL, NULL, NULL, NULL, 'comment'),
                (13, 'erin', TIMESTAMPTZ '2026-07-02 14:00:00+00', 999, 80, 999, NULL, NULL, NULL, NULL, 'comment'),
                (14, 'frank', TIMESTAMPTZ '2026-07-02 15:00:00+00', 500, 60, NULL, NULL, NULL, NULL, NULL, 'comment');
            """
        )
        materialize_model(con, marts.stories)
        materialize_model(con, marts.comments)

        ibis_con = ibis.duckdb.from_connection(con)
        monkeypatch.setattr(
            "analytics.model.get_connection", lambda *_a, **_kw: ibis_con
        )
        assert execute_polars(stories.aggregate("story_count"))[
            "story_count"
        ].to_list() == [2]
        rates = execute_polars(
            comments.aggregate("comments.top_level_rate", "comments.nested_rate")
        ).row(0, named=True)
        assert (
            pytest.approx(
                rates["comments.top_level_rate"] + rates["comments.nested_rate"]
            )
            == 100.0
        )

        dashboard_path = (
            Path(__file__).resolve().parents[1] / "analytics" / "dashboard.py"
        )
        at = AppTest.from_file(dashboard_path, default_timeout=15).run()
        assert not at.exception

        metrics = {m.label: m.value for m in at.metric}
        assert metrics["Stories"] == "2"
        assert metrics["Total score"] == "25"
        assert metrics["Ingested comments"] == "5"
        assert metrics["Nested reply share"] == "40.0%"
        assert any(
            "duckdb.org" in df.value["domain"].to_list()
            for df in at.dataframe
            if "domain" in df.value.columns
        )
        assert any(
            len(df.value) == 7
            for df in at.dataframe
            if "day_of_week" in df.value.columns
        )
        assert any(
            "2 additional comments belong to pre-window stories" in c.value
            for c in at.caption
        )

        at.sidebar.segmented_control[0].set_value("Weekly").run()
        assert not at.exception

        at.sidebar.selectbox[0].set_value("Show HN").run()
        assert not at.exception

        at.sidebar.selectbox[1].set_value("alice").run()
        assert not at.exception

        at.sidebar.selectbox[1].set_value("bob").run()
        assert not at.exception
        assert len(at.warning) == 1

        # Single-day warehouse (min_date == max_date) renders caption + 1-point Altair chart cleanly
        con.execute("DELETE FROM raw.items WHERE item_id IN (2, 12, 13, 14)")
        st.cache_data.clear()
        at_single = AppTest.from_file(dashboard_path, default_timeout=15).run()
        assert not at_single.exception
        assert any(
            "Date range: 2026-07-01" in c.value for c in at_single.sidebar.caption
        )
    finally:
        st.cache_data.clear()
        con.close()
