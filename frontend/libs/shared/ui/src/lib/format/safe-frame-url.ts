import type { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';

/**
 * Hosts a dashboard iframe may load besides this site and `blob:` previews.
 * Signed storage links are `https:` on the storage host, so any `https:` is
 * allowed; plain `http:` and every other scheme (`javascript:`, `data:`,
 * `file:`) is not.
 */
const ALLOWED_PROTOCOLS = new Set(['https:', 'blob:']);

/**
 * Marks a URL as safe for an `<iframe [src]>` only when its scheme is one the
 * dashboard really embeds. Angular refuses to bind a resource URL it has not
 * been told to trust, and `bypassSecurityTrustResourceUrl` tells it to trust
 * anything, including a `javascript:` or `data:` URL that reached the value
 * through an API field. Checking the scheme first keeps that bypass narrow.
 */
export function safeFrameUrl(sanitizer: DomSanitizer, url: string | null): SafeResourceUrl | null {
  if (!url) return null;
  let parsed: URL;
  try {
    parsed = new URL(url, window.location.origin);
  } catch {
    return null;
  }
  const sameOrigin = parsed.origin === window.location.origin;
  if (!sameOrigin && !ALLOWED_PROTOCOLS.has(parsed.protocol)) return null;
  return sanitizer.bypassSecurityTrustResourceUrl(url);
}
