/** The Android package of the customer app (`mobile/apps/customer_app`). */
export const CUSTOMER_APP_PACKAGE = 'com.lpgagency.customer_app';

/** What an order id in a link address may look like (ours are UUIDs). */
const ORDER_ID = /^[A-Za-z0-9-]{1,64}$/;

export function isOrderId(value: string | null | undefined): value is string {
  return !!value && ORDER_ID.test(value);
}

/** The address a person opens to land on an order in the app (an Android App Link). */
export function customerAppOrderPath(orderId: string): string {
  return `/app/orders/${orderId}`;
}

/**
 * An Android "intent" address that opens the customer app on an order, for
 * the cases where tapping the https address does not (a link opened inside
 * another app's browser, or an App Link that is not verified yet). Chrome on
 * Android opens the app if it is installed and otherwise stays on the page.
 */
export function customerAppIntentUrl(
  host: string,
  orderId: string,
  fallbackToPage = false,
): string {
  const path = customerAppOrderPath(orderId);
  // Without the app, Chrome would do nothing; with this it opens the page at the
  // same address, which says how to get the app.
  const fallback = fallbackToPage
    ? `S.browser_fallback_url=${encodeURIComponent(`https://${host}${path}`)};`
    : '';
  return `intent://${host}${path}#Intent;scheme=https;package=${CUSTOMER_APP_PACKAGE};${fallback}end`;
}
