"""Allow-list HTML sanitization for admin-authored CMS and news rich text."""

import html
import re
from html.parser import HTMLParser

_ALLOWED_TAGS: frozenset[str] = frozenset(
    {
        "p",
        "br",
        "strong",
        "b",
        "em",
        "i",
        "u",
        "s",
        "h2",
        "h3",
        "h4",
        "ul",
        "ol",
        "li",
        "blockquote",
        "a",
        "table",
        "thead",
        "tbody",
        "tr",
        "th",
        "td",
        "hr",
        "code",
        "pre",
    }
)
_VOID_TAGS: frozenset[str] = frozenset({"br", "hr"})
_DROP_CONTENT_TAGS: frozenset[str] = frozenset({"script", "style", "iframe", "object", "embed"})
_SAFE_URL_RE = re.compile(r"^(https://|http://|mailto:|tel:|/|#)", re.IGNORECASE)


class _AllowListSanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._out: list[str] = []
        self._drop_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in _DROP_CONTENT_TAGS:
            self._drop_depth += 1
            return
        if self._drop_depth > 0 or t not in _ALLOWED_TAGS:
            return
        safe_attrs: list[str] = []
        if t == "a":
            href = dict(attrs).get("href") or ""
            if _SAFE_URL_RE.match(href.strip()):
                safe_attrs.append(f'href="{html.escape(href.strip(), quote=True)}"')
                if href.strip().lower().startswith(("http://", "https://")):
                    safe_attrs.append('rel="noopener noreferrer"')
        attr_str = (" " + " ".join(safe_attrs)) if safe_attrs else ""
        self._out.append(f"<{t}{attr_str}>")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _DROP_CONTENT_TAGS:
            if self._drop_depth > 0:
                self._drop_depth -= 1
            return
        if self._drop_depth > 0 or t not in _ALLOWED_TAGS or t in _VOID_TAGS:
            return
        self._out.append(f"</{t}>")

    def handle_data(self, data: str) -> None:
        if self._drop_depth > 0:
            return
        self._out.append(html.escape(data, quote=False))

    def get_html(self) -> str:
        return "".join(self._out)


def sanitize_html(raw_html: str) -> str:
    """Sanitize CMS rich text using `nh3` when installed, or a strict allow-list fallback."""
    if not raw_html:
        return ""
    try:
        import nh3

        return nh3.clean(
            raw_html,
            tags=set(_ALLOWED_TAGS),
            attributes={"a": {"href", "title"}},
            url_schemes={"http", "https", "mailto", "tel"},
            link_rel="noopener noreferrer",
        )
    except ImportError:
        parser = _AllowListSanitizer()
        parser.feed(raw_html)
        parser.close()
        return parser.get_html()
