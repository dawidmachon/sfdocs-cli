"""Source plugin base class."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class Container:
    """A top-level dumpable unit: a llms product or a help product-area."""
    id: str
    title: str
    source: str                 # "dev" | "help"
    count: int | None = None    # approx page count if known
    detail: str = ""


@dataclass
class Page:
    """One retrievable page."""
    key: str                    # canonical id (URL or article id)
    title: str = ""
    url: str = ""
    rel_path: str = ""          # store path relative to dump root
    container: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class TreeNode:
    label: str
    kind: str = "group"         # group | page
    id: str = ""
    count: int | None = None
    children: list = field(default_factory=list)

    def to_dict(self):
        d = {"label": self.label, "kind": self.kind}
        if self.id:
            d["id"] = self.id
        if self.count is not None:
            d["count"] = self.count
        if self.children:
            d["children"] = [c.to_dict() for c in self.children]
        return d


class Source(ABC):
    name: str = ""
    host: str = ""

    @abstractmethod
    def containers(self) -> list[Container]: ...

    @abstractmethod
    def iter_pages(self, container_id: str, limit: int | None = None) -> list[Page]:
        """All pages of one container (metadata only; may hit the network)."""

    @abstractmethod
    def fetch_page(self, page: Page) -> str:
        """Return page content as Markdown ('' if unavailable)."""

    def tree(self, container_id: str | None = None, deep: bool = False) -> TreeNode:
        raise NotImplementedError(f"{self.name}: tree not supported")

    def resolve(self, url_or_id: str) -> Page | None:
        return None
