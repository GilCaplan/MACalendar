"""Replication: one machine holds the main copy (the hub), others keep their own
synced copy (replicas). See ARCHITECTURE.md beside this file."""
from __future__ import annotations


def is_replica() -> bool:
    """Does this machine follow a hub (`sync.hub` set)? No readable config is a hub of its own."""
    try:
        from assistant.config import load_config
        return bool(load_config().sync.hub)
    except Exception:                    # noqa: BLE001
        return False
