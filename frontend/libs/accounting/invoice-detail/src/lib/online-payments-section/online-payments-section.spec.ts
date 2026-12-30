import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Subject, filter } from 'rxjs';
import {
  ApiConfiguration,
  WebSocketService,
  type OnlinePaymentEventResponse,
  type OnlinePaymentResponse,
} from '@lpg/shared/data-access';
import { PERMISSION_CHECKER } from '@lpg/shared/util';
import { OnlinePaymentsSection } from './online-payments-section';

function attempt(overrides: Partial<OnlinePaymentResponse> = {}): OnlinePaymentResponse {
  return {
    online_payment_id: 'op-1',
    order_id: 'o1',
    invoice_id: null,
    amount: '945.00',
    currency: 'INR',
    status: 'paid',
    provider: 'razorpay',
    payment_url: 'https://rzp.io/i/abc',
    expires_at: null,
    paid_at: '2026-12-29T04:39:00Z',
    payment_method: 'card',
    applied_to_invoice: true,
    created_at: '2026-12-29T04:30:00Z',
    provider_payment_id: 'pay_ok',
    method_detail: 'Visa credit card ending 4242',
    failure_reason: 'Card declined by the bank',
    failed_attempts: 2,
    last_failed_at: '2026-12-29T04:35:00Z',
    ...overrides,
  };
}

const EVENTS: OnlinePaymentEventResponse[] = [
  {
    event_id: 'evt_failed_1',
    event_type: 'payment.failed',
    outcome: 'applied',
    received_at: '2026-12-29T04:35:00Z',
    payload: { event: 'payment.failed', payment: { id: 'pay_failed', method: 'card' } },
  },
  {
    event_id: 'evt_paid_1',
    event_type: 'payment_link.paid',
    outcome: 'ignored',
    received_at: '2026-12-29T04:39:00Z',
    payload: { event: 'payment_link.paid' },
  },
];

/** Stands in for the realtime socket: `push` delivers a message as the server would. */
const messages = new Subject<{ type: string; [key: string]: unknown }>();
const realtime = {
  subscribeTo: () => undefined,
  on: (type: string) => messages.pipe(filter((message) => message.type === type)),
  reconnected$: new Subject<void>(),
};
const push = async (orderId: string | null, invoiceId: string | null = null) => {
  messages.next({ type: 'billing.changed', order_id: orderId, invoice_id: invoiceId });
  // Past every screen's debounce.
  await new Promise((resolve) => setTimeout(resolve, 600));
};

describe('OnlinePaymentsSection', () => {
  let http: HttpTestingController;

  async function create(
    permissions: string[],
    orderId = 'o1',
  ): Promise<ComponentFixture<OnlinePaymentsSection>> {
    await TestBed.configureTestingModule({
      imports: [OnlinePaymentsSection],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: WebSocketService, useValue: realtime },
        { provide: PERMISSION_CHECKER, useValue: signal({ permissions: new Set(permissions) }) },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(OnlinePaymentsSection);
    fixture.componentRef.setInput('orderId', orderId);
    http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
    return fixture;
  }

  const text = (el: HTMLElement) => (el.textContent ?? '').replace(/\s+/g, ' ').trim();
  const list = (orderId = 'o1') =>
    http.expectOne((r) => r.url === `http://test/api/v1/orders/${orderId}/online-payments`);

  afterEach(() => http.verify());

  it('reloads when this order changes, not another', async () => {
    const fixture = await create(['orders:read']);
    list().flush({ items: [attempt({ status: 'created', paid_at: null })] });

    await push('another-order');
    await push('o1');
    list().flush({ items: [attempt()] });
    fixture.detectChanges();

    expect(text(fixture.nativeElement)).toContain('Visa credit card ending 4242');
  });

  it('draws nothing for an order that was never offered online payment', async () => {
    const fixture = await create(['orders:read']);
    list().flush({ items: [] });
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('lpg-section-card')).toBeNull();
  });

  it('draws nothing, not an error, when the list cannot be loaded', async () => {
    const fixture = await create(['orders:read']);
    list().flush('nope', { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('lpg-section-card')).toBeNull();
    expect(text(fixture.nativeElement)).not.toContain('error');
  });

  it('shows what each try was for, how it was paid and why a try failed', async () => {
    const fixture = await create(['orders:read']);
    list().flush({
      items: [
        attempt(),
        attempt({
          online_payment_id: 'op-2',
          status: 'created',
          paid_at: null,
          payment_method: null,
          provider_payment_id: null,
          method_detail: null,
          failed_attempts: 1,
          failure_reason: null,
          amount: '120.00',
        }),
      ],
    });
    fixture.detectChanges();
    const shown = text(fixture.nativeElement);

    expect(shown).toContain('Online payments');
    expect(shown).toContain('₹945.00');
    expect(shown).toContain('Paid');
    expect(shown).toContain('Visa credit card ending 4242');
    expect(shown).toContain('pay_ok');
    expect(shown).toContain('2 failed tries · last: Card declined by the bank');
    expect(shown).toContain('₹120.00');
    expect(shown).toContain('Waiting for payment');
    expect(shown).toContain('1 failed try');
  });

  it('falls back to the method name when the gateway sent no masked detail', async () => {
    const fixture = await create(['orders:read']);
    list().flush({
      items: [attempt({ method_detail: null, payment_method: 'upi', failed_attempts: 0 })],
    });
    fixture.detectChanges();

    expect(text(fixture.nativeElement)).toContain('Upi');
    expect(text(fixture.nativeElement)).not.toContain('failed');
  });

  it('shows the payment id as plain text, with no way to open the log, without payments:audit', async () => {
    const fixture = await create(['orders:read']);
    list().flush({ items: [attempt()] });
    fixture.detectChanges();

    expect(text(fixture.nativeElement)).toContain('pay_ok');
    expect(fixture.nativeElement.querySelector('button')).toBeNull();
  });

  it('opens the gateway log from the payment id for the agency admin and accountant', async () => {
    const fixture = await create(['orders:read', 'payments:audit']);
    list().flush({ items: [attempt()] });
    fixture.detectChanges();

    (fixture.nativeElement.querySelector('button') as HTMLButtonElement).click();
    fixture.detectChanges();
    http.expectOne('http://test/api/v1/online-payments/op-1/events').flush({ items: EVENTS });
    fixture.detectChanges();

    const drawer = text(document.body);
    expect(drawer).toContain('Gateway log');
    expect(drawer).toContain('Notices from Razorpay');
    expect(drawer).toContain('Payment failed');
    expect(drawer).toContain('Payment link paid');
    expect(drawer).toContain('Applied');
    expect(drawer).toContain('Ignored');
    expect(drawer).toContain('Event evt_failed_1');
    expect(drawer).toContain('"method": "card"'); // what Razorpay sent, as kept
  });

  it('offers the log by name for an attempt that has no payment id yet', async () => {
    const fixture = await create(['orders:read', 'payments:audit']);
    list().flush({ items: [attempt({ provider_payment_id: null, status: 'created' })] });
    fixture.detectChanges();

    expect(text(fixture.nativeElement.querySelector('button'))).toBe('Gateway log');
  });

  it('says so when Razorpay has sent nothing yet, and when the log cannot be loaded', async () => {
    const fixture = await create(['orders:read', 'payments:audit']);
    list().flush({ items: [attempt()] });
    fixture.detectChanges();
    const open = () => (fixture.nativeElement.querySelector('button') as HTMLButtonElement).click();

    open();
    fixture.detectChanges();
    http.expectOne('http://test/api/v1/online-payments/op-1/events').flush({ items: [] });
    fixture.detectChanges();
    expect(text(document.body)).toContain('Razorpay has not sent anything about this payment yet.');

    open();
    fixture.detectChanges();
    http
      .expectOne('http://test/api/v1/online-payments/op-1/events')
      .flush('no', { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();
    expect(text(document.body)).toContain('Could not load the gateway log. Try again.');
  });

  it('loads the new order, and drops a late answer for the one it moved away from', async () => {
    const fixture = await create(['orders:read'], 'o1');
    const first = list('o1');

    fixture.componentRef.setInput('orderId', 'o2');
    fixture.detectChanges();
    const second = list('o2');
    second.flush({ items: [attempt({ amount: '200.00', provider_payment_id: 'pay_two' })] });
    first.flush({ items: [attempt({ amount: '999.00', provider_payment_id: 'pay_one' })] });
    fixture.detectChanges();

    expect(text(fixture.nativeElement)).toContain('pay_two');
    expect(text(fixture.nativeElement)).not.toContain('pay_one');
  });
});
