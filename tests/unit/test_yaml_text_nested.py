"""config.yaml edits land at the block's own level: a key absent from a block
that ends in a nested block is added beside the block's keys, not inside the
nested one, and an existing key is matched only at that level. Found when
todo.attachment_copies was written into todo.sync and never read."""
from __future__ import annotations

import yaml

from assistant.features import yaml_text

TEXT = "todo:\n  default_list: today\n  sync:\n    mode: today\n    auto: false\ntts:\n  mute: true\n"


def test_a_new_key_after_a_nested_block_stays_at_the_blocks_level():
    out = yaml_text.set_nested(TEXT, "todo", "attachment_copies", "every_device")
    got = yaml.safe_load(out)
    assert got["todo"]["attachment_copies"] == "every_device"
    assert got["todo"]["sync"] == {"mode": "today", "auto": False}
    assert got["tts"] == {"mute": True}


def test_a_key_is_matched_only_at_the_blocks_level_not_inside_a_nested_block():
    got = yaml.safe_load(yaml_text.set_nested(TEXT, "todo", "mode", "all"))
    assert got["todo"]["mode"] == "all" and got["todo"]["sync"]["mode"] == "today"


def test_an_existing_key_keeps_its_comment_and_four_space_blocks_work():
    text = "todo:\n    default_list: today  # where new to-dos go\n    sync:\n        mode: today\n"
    out = yaml_text.set_nested(text, "todo", "default_list", "all")
    assert "    default_list: all  # where new to-dos go" in out
    got = yaml.safe_load(yaml_text.set_nested(out, "todo", "extra", True))
    assert got["todo"] == {"default_list": "all", "sync": {"mode": "today"}, "extra": True}
