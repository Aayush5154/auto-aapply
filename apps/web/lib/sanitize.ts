/**
 * Minimal client-side HTML sanitiser for employer job descriptions.
 *
 * Job description HTML comes from third-party provider APIs, so it is treated as
 * untrusted. We render it, but only after stripping anything that can execute,
 * navigate, or load remote resources. This is deliberately allow-list based:
 * an unknown tag is unwrapped rather than kept.
 */

const ALLOWED_TAGS = new Set([
  "p", "br", "hr", "div", "span", "section", "article",
  "h1", "h2", "h3", "h4", "h5", "h6",
  "strong", "b", "em", "i", "u", "s", "small", "sub", "sup", "mark",
  "ul", "ol", "li", "dl", "dt", "dd",
  "blockquote", "pre", "code", "kbd", "samp",
  "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption", "colgroup", "col",
  "a", "img", "figure", "figcaption",
]);

const DROP_WITH_CONTENT = new Set([
  "script", "style", "iframe", "object", "embed", "form", "input", "button",
  "textarea", "select", "option", "link", "meta", "base", "noscript", "template",
  "svg", "math", "video", "audio", "source", "track", "canvas",
]);

const ALLOWED_ATTRS = new Set([
  "href", "src", "alt", "title", "colspan", "rowspan", "scope", "width", "height",
]);

function isSafeUrl(value: string): boolean {
  const trimmed = value.trim();
  if (!trimmed) return false;
  // Relative links are safe inside our own reading view; only absolute schemes
  // need checking.
  if (!/^[a-z][a-z0-9+.-]*:/i.test(trimmed)) return true;
  return /^(https?|mailto):/i.test(trimmed);
}

export function sanitizeJobHtml(html: string | null | undefined): string {
  if (!html) return "";
  if (typeof window === "undefined" || typeof DOMParser === "undefined") return "";

  const doc = new DOMParser().parseFromString(`<body>${html}</body>`, "text/html");
  const body = doc.body;

  // Depth-first so that removed containers take their subtrees with them.
  const elements = Array.from(body.querySelectorAll("*"));
  for (const element of elements) {
    const tag = element.tagName.toLowerCase();

    if (DROP_WITH_CONTENT.has(tag)) {
      element.remove();
      continue;
    }

    if (!ALLOWED_TAGS.has(tag)) {
      // Unknown wrapper: keep the text, discard the element.
      element.replaceWith(...Array.from(element.childNodes));
      continue;
    }

    for (const attribute of Array.from(element.attributes)) {
      const name = attribute.name.toLowerCase();
      const isUrlAttribute = name === "href" || name === "src";
      if (!ALLOWED_ATTRS.has(name) || name.startsWith("on")) {
        element.removeAttribute(attribute.name);
        continue;
      }
      if (isUrlAttribute && !isSafeUrl(attribute.value)) {
        element.removeAttribute(attribute.name);
      }
    }

    if (tag === "a") {
      element.setAttribute("rel", "noreferrer noopener nofollow");
      element.setAttribute("target", "_blank");
    }
    if (tag === "img") {
      element.setAttribute("loading", "lazy");
      element.setAttribute("referrerpolicy", "no-referrer");
    }
  }

  return body.innerHTML;
}
