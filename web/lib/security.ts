/**
 * The browser runs only scripts that carry this page's one-time code.
 * The share pages draw their charts with styles, so styles (not scripts) are free there.
 */
export function securityHeaders(nonce: string, dev: boolean, charts = false): Record<string, string> {
  return {
    "Content-Security-Policy": [
      "default-src 'self'",
      `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
      `style-src 'self' ${dev || charts ? "'unsafe-inline'" : `'nonce-${nonce}'`}`,
      `img-src 'self' data:${charts ? " blob:" : ""}`,
      "connect-src 'self'",
      "object-src 'none'",
      "base-uri 'none'",
      "form-action 'self'",
      "frame-ancestors 'none'",
    ].join("; "),
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cache-Control": "private, no-store",
  };
}
