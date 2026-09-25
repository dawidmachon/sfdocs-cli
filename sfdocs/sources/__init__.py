"""Source registry."""
from __future__ import annotations

from .base import Container, Page, Source, TreeNode
from .devdocs import DevDocsSource
from .helpportal import HelpPortalSource

_SOURCES: dict[str, Source] = {}


def get_source(name: str, **kwargs) -> Source:
    """Shared source instances (per process)."""
    if name == "dev":
        _SOURCES.setdefault("dev", DevDocsSource(**kwargs))
    elif name == "help":
        _SOURCES.setdefault("help", HelpPortalSource(**kwargs))
    else:
        raise KeyError(f"unknown source '{name}' (available: dev, help)")
    return _SOURCES[name]


__all__ = ["Container", "Page", "Source", "TreeNode",
           "DevDocsSource", "HelpPortalSource", "get_source"]
