import { map, merge, Observable } from 'rxjs';
import type { WebSocketService } from './websocket.service';

/** `billing.changed` over the realtime socket (`realtime_handlers.py`): ids only. */
export interface BillingChange {
  type: 'billing.changed';
  order_id: string | null;
  invoice_id: string | null;
}

/**
 * Invoice and online payment changes, for a screen showing either. `null` means
 * the socket came back after a drop, so anything may have changed.
 */
export function billingChanges$(ws: WebSocketService): Observable<BillingChange | null> {
  ws.subscribeTo('billing');
  return merge(ws.on<BillingChange>('billing.changed'), ws.reconnected$.pipe(map(() => null)));
}
