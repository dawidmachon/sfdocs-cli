"""HTML -> Markdown converters for the three page formats Salesforce serves.

  * dita      - legacy developer-docs content (get_document_content API):
                helpHeadN headings, pre.codeblock brush:<lang>, div.box.message.*,
                featureTable tables, codeph/parmname/systemoutput inline code.
  * help_xhtml- help.salesforce.com articles (Content__c): SLDS classes,
                slds-box callouts, slds-breadcrumb noise.
  * lwr       - new developer-docs SSR pages: doc-heading, dx-code-block,
                doc-content-callout custom elements.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, Tag

# ---------------------------------------------------------------------------
# generic tree renderer (shared by all three converters)

_CODEISH = {"code", "codeph", "parmname", "systemoutput", "msgph", "varname"}
_BOLD = {"strong", "b", "uicontrol"}
_ITAL = {"em", "i"}


class _Ctx:
    def __init__(self, base: str, note_selectors: list[str]):
        self.base = base
        self.note_selectors = note_selectors  # (tag, class-substr) pairs = callouts


def _inline(node, ctx: _Ctx) -> str:
    if isinstance(node, NavigableString):
        return str(node)
    if not isinstance(node, Tag):
        return ""
    n = node.name
    classes = node.get("class") or []
    if n in _BOLD or set(classes) & _BOLD:
        inner = "".join(_inline(c, ctx) for c in node.children).strip()
        return f"**{inner}**" if inner else ""
    if n in _ITAL or set(classes) & _ITAL:
        inner = "".join(_inline(c, ctx) for c in node.children).strip()
        return f"*{inner}*" if inner else ""
    if n in _CODEISH or set(classes) & _CODEISH:
        return f"`{''.join(_inline(c, ctx) for c in node.children).strip()}`"
    if n == "a":
        href = node.get("href", "")
        txt = "".join(_inline(c, ctx) for c in node.children).strip() or href
        if href and not href.startswith(("http", "#", "mailto", "/")):
            if href.startswith("atlas."):                     # dev cross-guide ref
                href = "https://developer.salesforce.com/docs/" + href
            else:
                href = urljoin(ctx.base, href)
        elif href.startswith("/"):
            if href.startswith("/docs/"):
                # /docs/... always lives on the developer portal,
                # even inside help-portal content
                href = "https://developer.salesforce.com" + href
            else:
                href = urljoin(ctx.base, href)
        return f"[{txt}]({href})" if href else txt
    if n == "br":
        return "\n"
    if n == "img":
        src = node.get("src", "")
        if not src:
            return ""
        if not src.startswith("http"):
            src = urljoin(ctx.base, src)
        return f"[{node.get('alt', 'image')}]({src})"
    if n == "span" and "title" in classes:
        return ""
    return "".join(_inline(c, ctx) for c in node.children)


def _btext(node, ctx: _Ctx) -> str:
    return re.sub(r"\s*\n\s*", " ", "".join(_inline(c, ctx) for c in node.children)).strip()


def _table_md(tb: Tag, ctx: _Ctx) -> str:
    rows = []
    head = tb.find("thead")
    if head:
        cells = head.find_all(["th", "td"])
        if cells:
            rows.append([_btext(c, ctx) for c in cells])
    body = tb.find("tbody") or tb
    for tr in body.find_all("tr"):
        tds = tr.find_all(["td", "th"])
        if tds:
            rows.append([_btext(td, ctx) for td in tds])
    if not rows:
        return ""
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * ncol]
    for r in rows[1:]:
        out.append("| " + " | ".join(c.replace("|", "\\|") for c in r) + " |")
    return "\n".join(out) + "\n"


def _render(el, ctx: _Ctx) -> str:
    if isinstance(el, NavigableString):
        t = str(el).strip()
        return f" {t} " if t else ""
    if not isinstance(el, Tag):
        return ""
    n = el.name
    classes = el.get("class") or []
    cs = " ".join(classes)

    # callouts (converter-specific selectors)
    for sel_tag, sel_cls in ctx.note_selectors:
        if n == sel_tag and sel_cls in cs:
            label = ""
            ttl = el.find(class_=re.compile("title|notetitle|slds-text-title_caps"))
            if ttl:
                label = ttl.get_text(strip=True)
                ttl.decompose()
            for img in el.find_all("img", src=re.compile("icon_")):
                img.decompose()
            inner = re.sub(r"[ \t]*\n[ \t]*", "\n", _render_children(el, ctx))
            if inner.strip():
                return "\n" + "\n".join(
                    ("> **" + label + ":** " if i == 0 and label else "> ") + l
                    for i, l in enumerate(inner.strip().splitlines())) + "\n"
            return ""

    if n in ("h1", "h2", "h3", "h4", "h5", "h6"):
        lvl = int(n[1])
        for c in classes:
            m = re.match(r"helpHead(\d)", c)
            if m:
                lvl = int(m.group(1))
                break
        return f"\n{'#' * lvl} {_btext(el, ctx)}\n"
    if n == "p":
        t = _btext(el, ctx)
        return f"\n{t}\n" if t else ""
    if n in ("ul", "ol"):
        lines = []
        for i, li in enumerate(el.find_all("li", recursive=False), 1):
            sub = ""
            for nested in li.find_all(["ul", "ol"], recursive=False):
                sub += "\n" + "\n".join("    " + l for l in _render(nested, ctx).splitlines())
                nested.extract()
            prefix = f"{i}." if n == "ol" else "-"
            lines.append(f"{prefix} {_btext(li, ctx)}{sub}")
        return "\n" + "\n".join(lines) + "\n"
    if n == "table":
        return "\n" + _table_md(el, ctx)
    if n == "pre":
        lang = ""
        for c in classes:
            m = re.match(r"brush:\s*(\w+)", c)
            if m:
                lang = {"plain": "", "js": "javascript"}.get(m.group(1).lower(),
                                                             m.group(1).lower())
                break
        return f"\n```{lang}\n{el.get_text().strip()}\n```\n"
    if n == "dl":
        lines = []
        for dt in el.find_all("dt"):
            dd = dt.find_next_sibling("dd")
            lines.append(f"- **{_btext(dt, ctx)}**" + (f" — {_btext(dd, ctx)}" if dd else ""))
        return "\n" + "\n".join(lines) + "\n"
    if n == "blockquote":
        return "\n" + "\n".join("> " + l
                                for l in _render_children(el, ctx).splitlines()) + "\n"
    if n == "doc-content-callout":
        label = el.get("header", "")
        inner = re.sub(r"[ \t]*\n[ \t]*", "\n", _render_children(el, ctx))
        if inner.strip():
            return "\n" + "\n".join(
                ("> **" + label + ":** " if i == 0 and label else "> ") + l
                for i, l in enumerate(inner.strip().splitlines())) + "\n"
        return ""
    if n == "doc-heading":
        lvl = int(el.get("aria-level", 2) or 2)
        return f"\n{'#' * lvl} {el.get('header', '')}\n"
    if n == "dx-code-block":
        lang = el.get("language", "") or ""
        code = el.get("code-block", "") or ""
        return f"\n```{lang}\n{code.strip()}\n```\n"
    if n in ("script", "style", "nav", "head"):
        return ""
    # containers & unknown elements: recurse
    return _render_children(el, ctx)


def _render_children(el, ctx: _Ctx) -> str:
    return "".join(_render(c, ctx) for c in el.children)


def _cleanup(md: str, doc_title: str | None, drop_first_h1: bool) -> str:
    md = re.sub(r"[ \t]+\n", "\n", md)
    md = re.sub(r"\n{3,}", "\n\n", md).strip()
    if drop_first_h1 and doc_title and md.startswith(f"# {doc_title}"):
        md = md[len(f"# {doc_title}"):].lstrip()
    return md


# ---------------------------------------------------------------------------
# public converters

def dita_to_markdown(content_html: str, base_url: str, doc_title: str) -> str:
    """Legacy developer-docs content HTML -> Markdown."""
    soup = BeautifulSoup(content_html, "html.parser")
    ctx = _Ctx(base_url, [("div", "message"), ("div", "note"),
                          ("div", "caution"), ("div", "tip")])
    md = _render_children(soup, ctx)
    md = _cleanup(md, doc_title, drop_first_h1=True)
    return f"# {doc_title}\n\n{md}\n" if md else ""


def help_xhtml_to_markdown(content_xhtml: str, doc_title: str) -> str:
    """help.salesforce.com Content__c XHTML -> Markdown."""
    soup = BeautifulSoup(content_xhtml, "html.parser")
    body = soup.find("body") or soup
    for sel_tag, attrs in [("ol", {"class": "slds-breadcrumb"}), ("script", {}),
                           ("style", {}), ("p", {"class": "slds-assistive-text"})]:
        for x in body.find_all(sel_tag, attrs):
            x.decompose()
    ctx = _Ctx("https://help.salesforce.com/s/", [("div", "slds-box")])
    md = _render_children(body, ctx)
    md = _cleanup(md, doc_title, drop_first_h1=True)
    return f"# {doc_title}\n\n{md}\n"


def lwr_html_to_markdown(page_html: str, base_url: str) -> str:
    """New developer-docs SSR page (full HTML) -> Markdown. Returns '' if no content."""
    soup = BeautifulSoup(page_html, "html.parser")
    root = soup.find("doc-content-layout")
    if root is None:
        return ""
    ctx = _Ctx(base_url, [("doc-content-callout", "doc-content-callout")])
    md = _render_children(root, ctx)
    md = _cleanup(md, None, drop_first_h1=False)
    return md + "\n" if md else ""
