"""Security headers for HTML documents served inline (artifacts and the CV)."""

# No scripts, plugins, forms, external connections or framing by other origins.
CONTENT_SECURITY_POLICY = (
    "default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src data:; "
    "font-src data:; connect-src 'none'; object-src 'none'; frame-ancestors 'self'; "
    "form-action 'none'; base-uri 'none'"
)

DOCUMENT_SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-store",
}

# JSON responses that carry rendered HTML or profile drafts: never sniffed, never cached.
JSON_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-store",
}
