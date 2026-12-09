from typing import Any

import ibis
from ibis import _

from transformation.engine.compiler import doc, model
from transformation.models.sources import raw_items


def extract_domain(url: Any) -> Any:
    """Extract the normalized root hostname from a story URL expression."""
    return url.lower().re_extract(r"https?://(?:www\.)?([^/?#:]+)", 1).nullif("")


def classify_story(title: Any, url: Any) -> Any:
    """Classify a Hacker News story into editorial format buckets."""
    return ibis.cases(
        (title.startswith("Show HN:"), "Show HN"),
        (title.startswith("Ask HN:"), "Ask HN"),
        (title.startswith("Tell HN:"), "Tell HN"),
        (title.startswith("Launch HN:"), "Launch HN"),
        (url.isnull(), "Self-Post"),
        else_="Link",
    )


@model(db_schema="marts", materialized="view", primary_key="story_id")
def stories() -> ibis.Table:
    """Hacker News stories (posts) containing author, score (points), format, domain, URLs, and comment counts."""
    return raw_items.filter(_.type == "story").select(
        story_id=doc(_.item_id, "Unique identifier of the story."),
        author=_.author,
        created_at=_.created_at,
        title=_.title,
        url=_.url,
        domain=doc(
            extract_domain(_.url),
            "Normalized root hostname extracted from the story URL.",
        ),
        story_type=doc(
            classify_story(_.title, _.url),
            "Editorial story format (Link, Show HN, Ask HN, Tell HN, Launch HN, or Self-Post).",
        ),
        hn_url=doc(
            "https://news.ycombinator.com/item?id=" + _.item_id.cast("string"),
            "Canonical Hacker News discussion thread URL.",
        ),
        score=_.score,
        comment_count=_.comment_count,
    )


@model(db_schema="marts", materialized="view", primary_key="comment_id")
def comments() -> ibis.Table:
    """Hacker News comments containing character length, thread depth flag, and parent/root story references."""
    return raw_items.filter(_.type == "comment").select(
        comment_id=doc(_.item_id, "Unique identifier of the comment."),
        author=_.author,
        created_at=_.created_at,
        parent_id=_.parent_id,
        story_id=_.story_id,
        is_top_level=doc(
            (_.parent_id == _.story_id).fill_null(False),
            "Whether the comment replies directly to the root story rather than another comment.",
        ),
        text_length=_.text_length,
    )
