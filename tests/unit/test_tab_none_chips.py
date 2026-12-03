"""An unset priority and a "none" tag are no chip: a task card shows only what it has."""
from assistant.playground.routes import _item


def test_a_none_tag_is_left_out_of_the_tag_list():
    row = {"id": 1, "title": "Buy shoes", "tags": ["Wishlist", "none"], "priority": "none"}
    assert _item(row, "todos")["tags"] == "Wishlist"


def test_only_none_leaves_no_tags():
    assert _item({"id": 2, "title": "x", "tags": ["None"]}, "todos")["tags"] == ""


