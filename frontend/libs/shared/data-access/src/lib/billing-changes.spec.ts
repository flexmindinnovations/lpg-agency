import { Subject } from 'rxjs';
import { billingChanges$, type BillingChange } from './billing-changes';
import type { WebSocketService } from './websocket.service';

describe('billingChanges$', () => {
  it('subscribes, passes each change on, and reports a reconnect as null', () => {
    const intents: string[] = [];
    const messages = new Subject<BillingChange>();
    const reconnected = new Subject<void>();
    const ws = {
      subscribeTo: (intent: string) => intents.push(intent),
      on: () => messages,
      reconnected$: reconnected,
    } as unknown as WebSocketService;
    const seen: (BillingChange | null)[] = [];
    const change: BillingChange = { type: 'billing.changed', order_id: 'o1', invoice_id: null };

    billingChanges$(ws).subscribe((value) => seen.push(value));
    messages.next(change);
    reconnected.next();

    expect(intents).toEqual(['billing']);
    expect(seen).toEqual([change, null]);
  });
});
