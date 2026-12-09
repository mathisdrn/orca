import calendar
import datetime as dt
import sys
from pathlib import Path
from typing import Any, Literal

import altair as alt
import ibis
import polars as pl
import streamlit as st
from boring_semantic_layer import SemanticTable
from ibis import _

_PROJECT_ROOT = str(Path(__file__).resolve().parents[1])
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from analytics import model

CACHE_TTL = 3600

st.set_page_config(
    page_title="HackerNews dashboard",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="auto",
)


@st.cache_data(show_spinner=False, ttl=CACHE_TTL)
def _execute_query(sql: str, conn_id: int, _expr: ibis.Table) -> pl.DataFrame:
    """Execute an Ibis query against DuckLake, keyed by SQL and backend instance."""
    del sql, conn_id
    return model.execute_polars(_expr)


def _run_polars(query: ibis.Table | SemanticTable) -> pl.DataFrame:
    """Compile an Ibis or BSL query to SQL and return its cached Polars DataFrame."""
    expr = query.to_untagged() if isinstance(query, SemanticTable) else query
    return _execute_query(
        ibis.to_sql(expr, dialect="duckdb"),
        id(model.get_connection()),
        expr,
    )


def _num(label: str, fmt: str = "localized") -> Any:
    """Build a compact Streamlit NumberColumn configuration."""
    return st.column_config.NumberColumn(label, format=fmt)


def _pct(label: str) -> Any:
    """Build a compact percentage Streamlit NumberColumn configuration."""
    return st.column_config.NumberColumn(label, format="%.1f%%")


def _bar(label: str, series: pl.Series) -> Any:
    """Build a Streamlit ProgressColumn scaled to the series maximum."""
    return st.column_config.ProgressColumn(
        label,
        format="localized",
        min_value=0,
        max_value=max(1, max(series.drop_nulls().to_list(), default=1)),
    )


def _table(
    df: pl.DataFrame,
    column_config: dict[str, Any],
    *,
    height: int | Literal["auto"] = "auto",
) -> None:
    """Render a full-width index-free Streamlit dataframe."""
    st.dataframe(
        df,
        column_config=column_config,
        hide_index=True,
        height=height,
        width="stretch",
    )


def _render_dual_axis_trend_chart(df: pl.DataFrame, grain: str) -> None:
    """Render a dual-axis Altair line chart for story and comment volume."""
    scale = alt.Scale(domain=["Stories", "Comments"], range=["#18181B", "#D95D1E"])
    show_pts = grain == "week" or len(df) < 7
    base: Any = alt.Chart(df).encode(
        x=alt.X(f"{grain}:T", title=None),
        tooltip=[
            alt.Tooltip(f"{grain}:T", title="Date", format="%Y-%m-%d"),
            alt.Tooltip("story_count:Q", title="Stories", format=",.0f"),
            alt.Tooltip("total_comments:Q", title="Comments", format=",.0f"),
        ],
    )
    stories_line = (
        base
        .transform_calculate(s="'Stories'")
        .mark_line(strokeWidth=2.5, point=show_pts)
        .encode(
            y=alt.Y(
                "story_count:Q",
                axis=alt.Axis(
                    title="Stories", titleColor="#18181B", labelColor="#18181B"
                ),
            ),
            color=alt.Color(
                "s:N", scale=scale, legend=alt.Legend(orient="top", title=None)
            ),
        )
    )
    comments_line = (
        base
        .transform_calculate(s="'Comments'")
        .mark_line(strokeWidth=2.5, point=show_pts)
        .encode(
            y=alt.Y(
                "total_comments:Q",
                axis=alt.Axis(
                    title="Comments",
                    titleColor="#D95D1E",
                    labelColor="#D95D1E",
                    orient="right",
                    grid=False,
                ),
            ),
            color=alt.Color("s:N", scale=scale),
        )
    )
    layered: Any = alt.layer(stories_line, comments_line)
    chart = layered.resolve_scale(y="independent").properties(height=300)
    st.altair_chart(chart, width="stretch")


# -----------------------------------------------------------------------------
# Sidebar filters & shared semantic slices
# -----------------------------------------------------------------------------

bounds = _run_polars(model.stories.aggregate("min_created_at", "max_created_at")).row(
    0, named=True
)
min_datetime, max_datetime = bounds["min_created_at"], bounds["max_created_at"]

if min_datetime is None or max_datetime is None:
    st.info("No stories available in the warehouse yet.")
    st.stop()

story_types_list = _run_polars(
    model.stories
    .group_by("story_type")
    .aggregate("story_count")
    .order_by(_.story_count.desc())
)["story_type"].to_list()

top_authors_list = _run_polars(
    model.stories
    .filter(_.author.notnull())
    .group_by("author")
    .aggregate("story_count")
    .order_by(_.story_count.desc())
    .limit(50)
)["author"].to_list()

min_date, max_date = min_datetime.date(), max_datetime.date()

st.sidebar.title("🔍 Story filters")
story_type = st.sidebar.selectbox("Story type", ["All stories", *story_types_list])
if min_date == max_date:
    date_range = (min_date, max_date)
    st.sidebar.caption(f"Date range: {min_date}")
else:
    date_range = st.sidebar.slider(
        "Date range",
        min_value=min_date,
        max_value=max_date,
        value=(min_date, max_date),
        format="YYYY-MM-DD",
    )
author = (
    st.sidebar.selectbox(
        "Story submitter",
        ["All", *top_authors_list],
        accept_new_options=True,
        help="Filter stories (and discussions on those stories) by submitter username.",
    )
    or "All"
)
time_grain = (
    st.sidebar.segmented_control(
        "Trend granularity",
        ["Daily", "Weekly"],
        default="Daily",
    )
    or "Daily"
)
limit_n = st.sidebar.slider("Top items count", min_value=5, max_value=50, value=10)

st.sidebar.divider()
st.sidebar.caption(f"Latest story: {max_datetime.strftime('%Y-%m-%d %H:%M UTC')}")
st.sidebar.caption(
    "[Dagster UI](https://orca-datawarehouse.dev/orchestration/) · "
    "[GitHub](https://github.com/mathisdrn/orca)"
)

start_date, end_date = date_range

filtered_stories = model.stories.filter(
    model.in_utc_date_range(_.created_at, start_date, end_date)
)
if story_type != "All stories":
    filtered_stories = filtered_stories.filter(_.story_type == story_type)
if author != "All":
    filtered_stories = filtered_stories.filter(_.author == author)

filtered_comments = model.comments.filter(
    model.in_utc_date_range(_["comments.created_at"], start_date, end_date)
)
if story_type != "All stories":
    filtered_comments = filtered_comments.filter(_["stories.story_type"] == story_type)
if author != "All":
    filtered_comments = filtered_comments.filter(_["stories.author"] == author)

# -----------------------------------------------------------------------------
# Overview KPIs & trends
# -----------------------------------------------------------------------------

kpi = _run_polars(
    filtered_stories.aggregate(
        "story_count",
        "unique_author_count",
        "total_score",
        "avg_score",
        "median_score",
        "total_comments",
        "comments_per_point",
        "discussion_rate",
        "traction_rate",
    )
).row(0, named=True)
story_count = kpi["story_count"] or 0

if story_count == 0:
    st.warning("No stories found for the selected filters.")
    st.stop()

window_days = (end_date - start_date).days + 1

st.title("HackerNews dashboard")
st.caption(
    f"Exploring **{story_count:,}** stories across **{window_days:,}** days "
    f"(**{start_date}** to **{end_date}**) — powered by **Boring Semantic Layer**, **Ibis**, and **DuckLake**."
)

r1c1, r1c2, r1c3, r1c4 = st.columns(4)
r1c1.metric("Stories", f"{story_count:,}")
r1c2.metric("Unique submitters", f"{kpi['unique_author_count']:,}")
r1c3.metric("Total score", f"{kpi['total_score']:,}")
r1c4.metric(
    "Story comments",
    f"{kpi['total_comments']:,}",
    help="Sum of comment counts reported on stories created in this window.",
)

r2c1, r2c2, r2c3, r2c4 = st.columns(4)
r2c1.metric(
    "Avg score / story",
    f"{kpi['avg_score']:.1f}",
    help=f"Mean points per story (median {kpi['median_score']:.0f} — HackerNews scores are heavily right-skewed).",
)
r2c2.metric(
    "Discussion rate",
    f"{kpi['discussion_rate']:.1f}%",
    help="Share of submitted stories that received at least one comment.",
)
r2c3.metric(
    "Traction rate (≥10 pts)",
    f"{kpi['traction_rate']:.1f}%",
    help="Share of submitted stories reaching at least 10 points.",
)
r2c4.metric(
    "Comments / point",
    f"{kpi['comments_per_point']:.2f}",
    help="Total story comments divided by total score — a proxy for debate intensity.",
)

grain = "day" if time_grain == "Daily" else "week"
queried_trends = _run_polars(
    filtered_stories
    .group_by(grain)
    .aggregate("story_count", "total_comments")
    .order_by(grain)
)
if grain == "day":
    spine_dates = pl.date_range(start_date, end_date, interval="1d", eager=True)
else:
    start_mon = start_date - dt.timedelta(days=start_date.weekday())
    end_mon = end_date - dt.timedelta(days=end_date.weekday())
    spine_dates = pl.date_range(start_mon, end_mon, interval="1w", eager=True)
trends_df = (
    pl
    .DataFrame({grain: spine_dates})
    .join(queried_trends, on=grain, how="left")
    .fill_null(0)
)
st.markdown(f"**{time_grain} stories and comments trend**")
_render_dual_axis_trend_chart(trends_df, grain)
if grain == "week" and len(trends_df) > 1:
    st.caption(
        "Note: the first and last weekly buckets may be partial if the selected date range starts or ends mid-week."
    )

# -----------------------------------------------------------------------------
# What gets submitted vs. what resonates
# -----------------------------------------------------------------------------
st.divider()
st.header("What gets submitted vs. what resonates")

story_types_df = _run_polars(
    filtered_stories
    .group_by("story_type")
    .aggregate(
        "story_count",
        "story_share",
        "avg_score",
        "median_score",
        "discussion_rate",
        "traction_rate",
        "avg_comments",
        "comments_per_point",
    )
    .order_by(_.story_count.desc())
)
domains_df = _run_polars(
    filtered_stories
    .filter(_.domain.notnull())
    .group_by("domain")
    .aggregate("story_count", "avg_score", "comments_per_point")
    .order_by(_.story_count.desc())
    .limit(limit_n)
)

st.markdown("**Engagement by story format**")
_table(
    story_types_df,
    {
        "story_type": "Format",
        "story_count": _num("Stories"),
        "story_share": _pct("Share"),
        "avg_score": _num("Avg score", "%.1f"),
        "median_score": _num("Median score", "%.0f"),
        "discussion_rate": _pct("Discussion rate"),
        "traction_rate": _pct("Traction ≥10 pts"),
        "avg_comments": _num("Avg comments", "%.1f"),
        "comments_per_point": _num("Comments / pt", "%.2f"),
    },
)

st.markdown(f"**Top {limit_n} linked domains**")
if domains_df.is_empty():
    st.info("No external link domains match the current filters.")
else:
    _table(
        domains_df,
        {
            "domain": "Domain",
            "story_count": _bar("Stories", domains_df["story_count"]),
            "avg_score": _num("Avg score", "%.1f"),
            "comments_per_point": _num("Comments / pt", "%.2f"),
        },
    )

# -----------------------------------------------------------------------------
# When HackerNews reads and votes (UTC)
# -----------------------------------------------------------------------------
st.divider()
st.header("When HackerNews reads and votes (UTC)")

queried_hourly = _run_polars(
    filtered_stories
    .group_by("hour_of_day")
    .aggregate("story_count", "avg_score")
    .order_by("hour_of_day")
)
hourly_df = (
    pl
    .DataFrame({
        "hour_of_day": pl.Series(range(24), dtype=queried_hourly.schema["hour_of_day"])
    })
    .join(queried_hourly, on="hour_of_day", how="left")
    .fill_null(0)
    .with_columns(
        pl.col("hour_of_day").cast(pl.String).str.zfill(2).alias("hour_label")
    )
)

queried_dow = _run_polars(
    filtered_stories.group_by("day_of_week_index").aggregate(
        "story_count", "avg_score", "avg_comments"
    )
)
full_weeks, rem_days = divmod(window_days, 7)
cal_days = [
    full_weeks + (1 if (i - start_date.weekday()) % 7 < rem_days else 0)
    for i in range(7)
]
dow_df = (
    pl
    .DataFrame({
        "day_of_week_index": pl.Series(
            range(7), dtype=queried_dow.schema["day_of_week_index"]
        ),
        "day_of_week": list(calendar.day_name),
        "day_short": list(calendar.day_abbr),
        "_cal_days": cal_days,
    })
    .join(queried_dow, on="day_of_week_index", how="left")
    .fill_null(0)
    .with_columns(
        pl
        .when(pl.col("_cal_days") > 0)
        .then(pl.col("story_count") / pl.col("_cal_days"))
        .otherwise(0.0)
        .alias("avg_daily_stories")
    )
)

hr_vol_col, hr_score_col = st.columns(2)
with hr_vol_col:
    st.markdown("**Hourly submission volume (UTC)**")
    st.bar_chart(
        hourly_df,
        x="hour_label",
        y="story_count",
        x_label="UTC hour",
        y_label="",
        sort=False,
        color="#18181B",
        height=240,
    )
with hr_score_col:
    st.markdown("**Hourly average score (UTC)**")
    st.bar_chart(
        hourly_df,
        x="hour_label",
        y="avg_score",
        x_label="UTC hour",
        y_label="",
        sort=False,
        color="#D95D1E",
        height=240,
    )

dow_chart_col, dow_table_col = st.columns(2)
with dow_chart_col:
    st.markdown("**Average stories per day of week**")
    st.bar_chart(
        dow_df,
        x="day_short",
        y="avg_daily_stories",
        x_label="",
        y_label="",
        sort=False,
        color="#18181B",
        height=260,
    )
with dow_table_col:
    st.markdown("**Weekday performance summary**")
    _table(
        dow_df.select(
            "day_of_week",
            "story_count",
            "avg_daily_stories",
            "avg_score",
            "avg_comments",
        ),
        {
            "day_of_week": "Day",
            "story_count": _num("Stories"),
            "avg_daily_stories": _num("Avg / day", "%.1f"),
            "avg_score": _num("Avg score", "%.1f"),
            "avg_comments": _num("Avg comments", "%.1f"),
        },
        height=260,
    )

# -----------------------------------------------------------------------------
# Inside the discussion threads
# -----------------------------------------------------------------------------
st.divider()
st.header("Inside the discussion threads")

c_kpi = _run_polars(
    filtered_comments.aggregate(
        "comments.comment_count",
        "comments.unique_author_count",
        "comments.nested_rate",
        "comments.avg_comment_length",
        "comments.median_comment_length",
    )
).row(0, named=True)
total_c = c_kpi["comments.comment_count"] or 0

if total_c == 0:
    st.info("No comments match the current filters.")
else:
    ck1, ck2, ck3, ck4 = st.columns(4)
    ck1.metric(
        "Ingested comments",
        f"{total_c:,}",
        help=(
            "Individual comment records posted in this window (differs from the overview "
            "story comment counts due to comments on pre-window stories and late arrivals "
            "after story snapshots)."
        ),
    )
    ck2.metric("Unique commenters", f"{c_kpi['comments.unique_author_count']:,}")
    ck3.metric(
        "Nested reply share",
        f"{c_kpi['comments.nested_rate']:.1f}%",
        help="Share of comments that reply to another comment rather than directly to the story.",
    )
    ck4.metric(
        "Avg comment length",
        f"{c_kpi['comments.avg_comment_length']:.0f} chars",
        help=f"Raw character length of ingested comment text, including HTML markup (median {c_kpi['comments.median_comment_length']:.0f} chars).",
    )

    c_by_type_df = _run_polars(
        filtered_comments
        .filter(_["stories.story_id"].notnull())
        .group_by("stories.story_type")
        .aggregate(
            "comments.comment_count",
            "comments.comment_share",
            "comments.top_level_comment_count",
            "comments.nested_rate",
            "comments.avg_comment_length",
            "comments.median_comment_length",
        )
        .order_by(_["comments.comment_count"].desc())
    )

    matched_c = (
        int(c_by_type_df["comments.comment_count"].sum())
        if not c_by_type_df.is_empty()
        else 0
    )
    unmatched_c = total_c - matched_c
    if unmatched_c > 0:
        st.caption(
            f"All {unmatched_c:,} comments in this window belong to pre-window stories or polls."
            if matched_c == 0
            else f"Format breakdown covers {matched_c:,} comments linked to stories in this dataset "
            f"({unmatched_c:,} additional comments belong to pre-window stories or polls)."
        )

    if not c_by_type_df.is_empty():
        st.markdown("**Comment breakdown by story format**")
        _table(
            c_by_type_df,
            {
                "stories.story_type": "Format",
                "comments.comment_count": _num("Comments"),
                "comments.comment_share": _pct("Share"),
                "comments.top_level_comment_count": _num("Top-level"),
                "comments.nested_rate": _pct("Nested share"),
                "comments.avg_comment_length": _num("Avg chars", "%.0f"),
                "comments.median_comment_length": _num("Median chars", "%.0f"),
            },
        )

# -----------------------------------------------------------------------------
# Breakout stories and community voices
# -----------------------------------------------------------------------------
st.divider()
st.header("Breakout stories and community voices")

tab_score, tab_comments = st.tabs([
    f"🏆 Top {limit_n} by score",
    f"💬 Top {limit_n} by comments",
])
for tab, sort_col in ((tab_score, "total_score"), (tab_comments, "total_comments")):
    with tab:
        sort_expr = (
            _.total_score.desc()
            if sort_col == "total_score"
            else _.total_comments.desc()
        )
        top_stories_df = _run_polars(
            filtered_stories
            .to_untagged()
            .select(
                _.title,
                _.hn_url,
                _.story_type,
                domain=_.domain.fill_null("—"),
                author=_.author,
                day=_.day,
                total_score=_.score.fill_null(0),
                total_comments=_.comment_count.fill_null(0),
            )
            .order_by(sort_expr)
            .limit(limit_n)
        )
        _table(
            top_stories_df,
            {
                "title": st.column_config.TextColumn("Story", width="large"),
                "hn_url": st.column_config.LinkColumn("HN", display_text="Open"),
                "story_type": "Format",
                "domain": "Domain",
                "author": "Author",
                "day": "Date",
                "total_score": (
                    _bar("Score", top_stories_df["total_score"])
                    if sort_col == "total_score"
                    else _num("Score")
                ),
                "total_comments": (
                    _bar("Comments", top_stories_df["total_comments"])
                    if sort_col == "total_comments"
                    else _num("Comments")
                ),
            },
        )

top_commenters_df = _run_polars(
    filtered_comments
    .filter(_["comments.author"].notnull())
    .group_by("comments.author")
    .aggregate(
        "comments.comment_count",
        "comments.nested_rate",
        "comments.avg_comment_length",
    )
    .order_by(_["comments.comment_count"].desc())
    .limit(limit_n)
)

if author == "All":
    top_submitters_df = _run_polars(
        filtered_stories
        .filter(_.author.notnull())
        .group_by("author")
        .aggregate("story_count", "total_score", "avg_score")
        .order_by(_.story_count.desc())
        .limit(limit_n)
    )
    voice_col1, commenters_col = st.columns(2)
    with voice_col1:
        st.subheader(f"✍️ Top {limit_n} story submitters")
        _table(
            top_submitters_df,
            {
                "author": "Author",
                "story_count": _num("Stories"),
                "total_score": _num("Total score"),
                "avg_score": _num("Avg score", "%.1f"),
            },
        )
else:
    commenters_col = st.container()

with commenters_col:
    st.subheader(
        f"🗣️ Top {limit_n} commenters"
        if author == "All"
        else f"🗣️ Top {limit_n} commenters on {author}'s stories"
    )
    if top_commenters_df.is_empty():
        st.info("No commenters match the current filters.")
    else:
        _table(
            top_commenters_df,
            {
                "comments.author": "Commenter",
                "comments.comment_count": _num("Comments"),
                "comments.nested_rate": _pct("Nested %"),
                "comments.avg_comment_length": _num("Avg chars", "%.0f"),
            },
        )
