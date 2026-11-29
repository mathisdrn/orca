import ibis
from ibis import _

from transformation.engine.compiler import doc, model
from transformation.models.sources import raw_items


@model(db_schema="marts", materialized="view", primary_key="story_id")
def stories() -> ibis.Table:
    """Hacker News stories (posts) containing author, score (points), title, URL, and comment counts."""
    return raw_items.filter(_.type == "story").select(
        story_id=doc(_.item_id, "Unique identifier of the story."),
        author=_.author,
        created_at=_.created_at,
        title=_.title,
        url=_.url,
        score=_.score,
        comment_count=_.comment_count,
    )


@model(db_schema="marts", materialized="view", primary_key="comment_id")
def comments() -> ibis.Table:
    """Hacker News comments containing character length and references to parent items and root stories."""
    return raw_items.filter(_.type == "comment").select(
        comment_id=doc(_.item_id, "Unique identifier of the comment."),
        author=_.author,
        created_at=_.created_at,
        parent_id=_.parent_id,
        text_length=_.text_length,
        story_id=_.story_id,
    )
