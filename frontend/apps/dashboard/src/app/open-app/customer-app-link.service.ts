import { DOCUMENT } from '@angular/common';
import { Injectable, inject } from '@angular/core';
import { DomSanitizer, type SafeUrl } from '@angular/platform-browser';
import { customerAppIntentUrl, isOrderId } from './customer-app-link';

/**
 * The "Open the app" address for an order (feature 88), shared by the public
 * pages that offer it. It only works from Chrome on Android, so on any other
 * device (or for anything that is not an order id) there is no address and the
 * page offers no button.
 */
@Injectable({ providedIn: 'root' })
export class CustomerAppLinkService {
  private readonly document = inject(DOCUMENT);
  private readonly sanitizer = inject(DomSanitizer);

  /**
   * [fallbackToPage]: when the app is not installed, show the page that says how
   * to get it, instead of staying where the person is.
   */
  intentUrlFor(
    orderId: string | null | undefined,
    options: { fallbackToPage?: boolean } = {},
  ): SafeUrl | null {
    const onAndroid = /Android/i.test(this.document.defaultView?.navigator.userAgent ?? '');
    if (!onAndroid || !isOrderId(orderId)) return null;
    // Built only from a checked id and this page's own host, so it is safe to
    // let through Angular's URL check (which does not know the intent: scheme).
    return this.sanitizer.bypassSecurityTrustUrl(
      customerAppIntentUrl(this.document.location.host, orderId, options.fallbackToPage),
    );
  }
}
