"""Text and HTML normalisation shared by ingestion, dedupe and matching."""

from __future__ import annotations

import hashlib
import html as html_lib
import re
import unicodedata

from bs4 import BeautifulSoup

_DROP_TAGS = ["script", "style", "iframe", "object", "embed", "form", "input",
              "button", "noscript", "svg", "meta", "link"]
_SAFE_ATTR_PREFIXES = ("href", "title", "alt", "colspan", "rowspan")


def clean_html(raw: str | None) -> str:
    """Unescape provider HTML, then keep a safe subset. Untrusted input."""
    if not raw:
        return ""
    unescaped = html_lib.unescape(raw)
    soup = BeautifulSoup(unescaped, "html.parser")
    for tag in soup.find_all(_DROP_TAGS):
        tag.decompose()
    for tag in soup.find_all(True):
        attrs = {}
        for name, value in tag.attrs.items():
            if not name.startswith(_SAFE_ATTR_PREFIXES):
                continue
            if isinstance(value, list):
                value = " ".join(value)
            if name == "href" and not re.match(r"^(https?://|mailto:|/)", value, re.I):
                continue
            attrs[name] = value
        tag.attrs = attrs
    return str(soup).strip()


def html_to_text(raw_html: str | None) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(html_lib.unescape(raw_html), "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for block in soup.find_all(["p", "div", "li", "h1", "h2", "h3", "h4", "tr"]):
        block.append("\n")
    text = soup.get_text(" ")
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def excerpt(text: str, limit: int = 240) -> str:
    clean = collapse(text)
    if len(clean) <= limit:
        return clean
    cut = clean[:limit].rsplit(" ", 1)[0]
    return cut + "…"


def strip_accents(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c))


_LEGAL_SUFFIXES = re.compile(
    r"\b(inc|incorporated|llc|ltd|limited|corp|corporation|gmbh|ag|sa|s\.a\.|bv|b\.v\.|"
    r"pvt|private|plc|co|company|technologies|technology|labs|group|holdings)\b\.?",
    re.I,
)


def normalize_company(name: str) -> str:
    value = strip_accents(name or "").lower()
    value = re.sub(r"[^a-z0-9&\s]", " ", value)
    value = _LEGAL_SUFFIXES.sub(" ", value)
    return collapse(value)


_TITLE_NOISE = re.compile(
    r"[\(\[]\s*(remote|hybrid|on[- ]?site|contract|full[- ]?time|part[- ]?time)\s*[\)\]]|"
    r"\s*[-–—]\s*(remote|hybrid|on[- ]?site)\s*$|"
    r"\b(hiring|urgent|immediate joiner)\b",
    re.I,
)


def normalize_title(title: str) -> str:
    value = strip_accents(title or "").lower()
    value = _TITLE_NOISE.sub(" ", value)
    value = re.sub(r"[^a-z0-9+#.\s]", " ", value)
    return collapse(value)


def primary_location(location: str | None) -> str:
    if not location:
        return ""
    first = re.split(r"[;|]", location)[0]
    first = re.sub(r"\b(remote|hybrid|on[- ]?site)\b", " ", first, flags=re.I)
    return collapse(strip_accents(first).lower())


def dedupe_key(company: str, title: str, location: str | None) -> str:
    payload = "|".join([normalize_company(company), normalize_title(title),
                        primary_location(location)])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def slugify(value: str) -> str:
    value = strip_accents(value or "").lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value[:80] or "item"
