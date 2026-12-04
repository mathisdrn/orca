from pathlib import Path

import duckdb
import ibis
import pytest
import streamlit as st
from ibis.common.exceptions import IbisTypeError
from ibis.expr import datatypes as dt_types
from streamlit.testing.v1 import AppTest

from analytics.model import validate_semantic_models
from transformation.models import marts


def test_semantic_models_offline_contract() -> None:
    """All BSL dimensions and measures compile against marts schemas without a DuckLake file."""
    schemas = validate_semantic_models()

    assert set(schemas) == {"stories", "comments"}
    assert "story_share" in schemas["stories"]
    assert "comments.comment_share" in schemas["comments"]
    assert "comments.nested_rate" in schemas["comments"]
    assert "stories.story_type" in schemas["comments"]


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
            if name != "text_length"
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
    """Render analytics/dashboard.py end-to-end over seeded in-memory DuckDB tables."""
    st.cache_data.clear()
    con = duckdb.connect()
    try:
        con.execute("CREATE SCHEMA marts")
        con.execute(
            """
            CREATE TABLE marts.stories (
                story_id BIGINT,
                author VARCHAR,
                created_at TIMESTAMPTZ,
                title VARCHAR,
                url VARCHAR,
                score BIGINT,
                comment_count BIGINT
            );
            CREATE TABLE marts.comments (
                comment_id BIGINT,
                author VARCHAR,
                created_at TIMESTAMPTZ,
                parent_id BIGINT,
                text_length BIGINT,
                story_id BIGINT
            );
            INSERT INTO marts.stories VALUES
                (1, 'alice', TIMESTAMPTZ '2026-07-01 10:00:00+00', 'Show HN: Orca', NULL, 20, 2),
                (2, 'bob', TIMESTAMPTZ '2026-07-02 12:00:00+00', 'DuckDB release', 'https://WWW.DuckDB.org/post', 5, 1);
            INSERT INTO marts.comments VALUES
                (10, 'carol', TIMESTAMPTZ '2026-07-01 11:00:00+00', 1, 100, 1),
                (11, 'carol', TIMESTAMPTZ '2026-07-01 12:00:00+00', 10, 200, 1),
                (12, 'dave', TIMESTAMPTZ '2026-07-02 13:00:00+00', 2, 50, 2);
            """
        )
        ibis_con = ibis.duckdb.from_connection(con)
        monkeypatch.setattr(
            "analytics.model.get_connection", lambda *_a, **_kw: ibis_con
        )

        dashboard_path = (
            Path(__file__).resolve().parents[1] / "analytics" / "dashboard.py"
        )
        at = AppTest.from_file(dashboard_path, default_timeout=15).run()
        assert not at.exception

        metrics = {m.label: m.value for m in at.metric}
        assert metrics["Stories"] == "2"
        assert metrics["Total score"] == "25"
        assert metrics["Nested reply share"] == "33.3%"
        assert any("duckdb.org" in md.value for md in at.markdown)

        at.sidebar.segmented_control[0].set_value("Weekly").run()
        assert not at.exception

        at.sidebar.selectbox[0].set_value("Show HN").run()
        assert not at.exception

        at.sidebar.selectbox[1].set_value("alice").run()
        assert not at.exception

        at.sidebar.selectbox[0].set_value("Tell HN").run()
        assert not at.exception
        assert len(at.warning) == 1
    finally:
        st.cache_data.clear()
        con.close()
