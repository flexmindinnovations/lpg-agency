import { TestBed } from '@angular/core/testing';
import { Meta } from '@angular/platform-browser';
import { ActivatedRoute, convertToParamMap } from '@angular/router';
import { of, throwError } from 'rxjs';
import { PaymentResultService, type PaymentResultResponse } from '@lpg/shared/data-access';
import { CONFIRM_MAX_CHECKS, CONFIRM_POLL_MS, PaymentResultPage } from './payment-result';

const RETURNED = {
  razorpay_payment_id: 'pay_abc',
  razorpay_payment_link_id: 'plink_abc',
  razorpay_payment_link_reference_id: 'b2f3c9e0-0000-4000-8000-000000000001',
  razorpay_payment_link_status: 'paid',
  razorpay_signature: 'sig_abc',
};

const PAID: PaymentResultResponse = {
  state: 'paid',
  order_number: 'ORD-1042',
  amount: '945.00',
  currency: 'INR',
  payment_id: 'pay_abc',
  method: 'Visa credit card ending 4242',
  paid_at: '2026-12-29T04:39:00Z',
};

async function open(query: Record<string, string>, get: jest.Mock) {
  await TestBed.configureTestingModule({
    imports: [PaymentResultPage],
    providers: [
      { provide: PaymentResultService, useValue: { get } },
      {
        provide: ActivatedRoute,
        useValue: { snapshot: { queryParamMap: convertToParamMap(query) } },
      },
    ],
  }).compileComponents();
  const fixture = TestBed.createComponent(PaymentResultPage);
  fixture.detectChanges();
  return fixture;
}

function text(fixture: { nativeElement: HTMLElement }): string {
  return (fixture.nativeElement.textContent ?? '').replace(/\s+/g, ' ').trim();
}

describe('PaymentResultPage', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it('sends the five values from the address to the server, unchanged', async () => {
    const get = jest.fn().mockReturnValue(of(PAID));
    await open(RETURNED, get);

    expect(get).toHaveBeenCalledTimes(1);
    expect(get).toHaveBeenCalledWith(RETURNED);
  });

  it('opened by hand with nothing from Razorpay, it asks nothing and says it cannot confirm', async () => {
    const get = jest.fn();
    const fixture = await open({}, get);

    expect(get).not.toHaveBeenCalled();
    expect(text(fixture)).toContain('We could not confirm this payment');
  });

  it('shows what was paid, for which order, and with what', async () => {
    const fixture = await open(RETURNED, jest.fn().mockReturnValue(of(PAID)));
    const shown = text(fixture);

    expect(shown).toContain('Payment received');
    expect(shown).toContain('Your payment for order ORD-1042 has been received');
    expect(shown).toContain('₹945.00');
    expect(shown).toContain('29 Dec 2026, 10:09');
    expect(shown).toContain('Visa credit card ending 4242');
    expect(shown).toContain('pay_abc');
  });

  it('leaves out a detail the server did not send, rather than showing a blank', async () => {
    const fixture = await open(
      RETURNED,
      jest.fn().mockReturnValue(of({ state: 'paid', amount: '100.00', currency: 'INR' })),
    );
    const shown = text(fixture);

    expect(shown).toContain('Your payment has been received');
    expect(shown).not.toContain('Order');
    expect(shown).not.toContain('Paid with');
    expect(shown).not.toContain('Payment ID');
  });

  it('keeps asking while the payment is being confirmed, then shows it as paid', async () => {
    const get = jest
      .fn()
      .mockReturnValueOnce(of({ state: 'confirming' }))
      .mockReturnValueOnce(of({ state: 'confirming' }))
      .mockReturnValue(of(PAID));
    const fixture = await open(RETURNED, get);
    expect(text(fixture)).toContain('We are confirming your payment');

    jest.advanceTimersByTime(CONFIRM_POLL_MS);
    fixture.detectChanges();
    expect(text(fixture)).toContain('We are confirming your payment');

    jest.advanceTimersByTime(CONFIRM_POLL_MS);
    fixture.detectChanges();
    expect(text(fixture)).toContain('Payment received');
    expect(get).toHaveBeenCalledTimes(3);

    jest.advanceTimersByTime(CONFIRM_POLL_MS * 5);
    expect(get).toHaveBeenCalledTimes(3); // nothing more once it is paid
  });

  it('stops asking after a while, says so, and asks again only when the customer does', async () => {
    const get = jest.fn().mockReturnValue(of({ state: 'confirming' }));
    const fixture = await open(RETURNED, get);

    jest.advanceTimersByTime(CONFIRM_POLL_MS * (CONFIRM_MAX_CHECKS + 5));
    fixture.detectChanges();
    expect(get).toHaveBeenCalledTimes(CONFIRM_MAX_CHECKS);
    expect(text(fixture)).toContain('Still confirming');
    expect(text(fixture)).toContain('you do not need to pay again');

    get.mockReturnValue(of(PAID));
    (fixture.nativeElement as HTMLElement).querySelector('button')?.click();
    fixture.detectChanges();
    expect(get).toHaveBeenCalledTimes(CONFIRM_MAX_CHECKS + 1);
    expect(text(fixture)).toContain('Payment received');
  });

  it('shows why a payment did not complete and offers to try again, only while the link is open', async () => {
    const fixture = await open(
      { ...RETURNED, razorpay_payment_link_status: 'created' },
      jest.fn().mockReturnValue(
        of({
          state: 'not_completed',
          failure_reason: 'Card declined by the bank',
          retry_url: 'https://rzp.io/i/abc',
        }),
      ),
    );

    expect(text(fixture)).toContain('Payment not completed');
    expect(text(fixture)).toContain('Card declined by the bank.');
    expect(text(fixture)).toContain('returns it automatically');
    const retry = (fixture.nativeElement as HTMLElement).querySelector('a');
    expect(retry?.getAttribute('href')).toBe('https://rzp.io/i/abc');
    expect(retry?.getAttribute('referrerpolicy')).toBe('no-referrer'); // the address has a signature
  });

  it('offers no way back to pay once the link is closed', async () => {
    const fixture = await open(
      RETURNED,
      jest.fn().mockReturnValue(of({ state: 'not_completed', retry_url: null })),
    );

    expect(text(fixture)).toContain('Payment not completed');
    expect((fixture.nativeElement as HTMLElement).querySelector('a')).toBeNull();
  });

  it('shows the same neutral message for any address the server could not verify', async () => {
    const fixture = await open(RETURNED, jest.fn().mockReturnValue(of({ state: 'unverified' })));
    const shown = text(fixture);

    expect(shown).toContain('We could not confirm this payment');
    expect(shown).toContain('contact your agency');
    expect(shown).not.toContain('Payment received');
    expect(shown).not.toContain('pay_abc');
  });

  it('says it could not check, without claiming anything about the payment, when the server is unreachable', async () => {
    const get = jest.fn().mockReturnValueOnce(throwError(() => new Error('offline')));
    const fixture = await open(RETURNED, get);
    expect(text(fixture)).toContain('We could not check your payment');
    expect(text(fixture)).toContain('Your payment is not affected');

    get.mockReturnValue(of(PAID));
    (fixture.nativeElement as HTMLElement).querySelector('button')?.click();
    fixture.detectChanges();
    expect(text(fixture)).toContain('Payment received');
  });

  it('keeps itself out of search engines while it is open, and stops asking when it is closed', async () => {
    const get = jest.fn().mockReturnValue(of({ state: 'confirming' }));
    const fixture = await open(RETURNED, get);
    const meta = TestBed.inject(Meta);
    expect(meta.getTag('name="robots"')?.content).toBe('noindex');

    fixture.destroy();

    expect(meta.getTag('name="robots"')).toBeNull();
    jest.advanceTimersByTime(CONFIRM_POLL_MS * 3);
    expect(get).toHaveBeenCalledTimes(1);
  });
});

describe('PaymentResultPage "Open the app"', () => {
  const ORDER_ID = 'b2f3c9e0-0000-4000-8000-000000000001';
  const ANDROID = 'Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/126.0 Mobile Safari/537.36';

  beforeEach(() => {
    jest.useFakeTimers();
    jest.spyOn(window.navigator, 'userAgent', 'get').mockReturnValue(ANDROID);
  });
  afterEach(() => {
    jest.useRealTimers();
    jest.restoreAllMocks();
  });

  const appLink = (fixture: { nativeElement: HTMLElement }) =>
    Array.from(fixture.nativeElement.querySelectorAll('a')).find((a) =>
      a.textContent?.includes('Open the app'),
    );

  it('offers it on a paid payment, opening that order, with the page that explains as the fallback', async () => {
    const fixture = await open(
      RETURNED,
      jest.fn().mockReturnValue(of({ ...PAID, order_id: ORDER_ID })),
    );

    const href = appLink(fixture)?.getAttribute('href') ?? '';
    expect(href).toContain(`intent://${window.location.host}/app/orders/${ORDER_ID}#Intent;`);
    expect(href).toContain('package=com.lpgagency.customer_app');
    expect(href).toContain(
      `S.browser_fallback_url=${encodeURIComponent(`https://${window.location.host}/app/orders/${ORDER_ID}`)}`,
    );
  });

  it('offers it beside "Try again" when a payment did not complete, and alone when the link is closed', async () => {
    const withRetry = await open(
      RETURNED,
      jest.fn().mockReturnValue(
        of({
          state: 'not_completed',
          order_id: ORDER_ID,
          retry_url: 'https://rzp.io/i/abc',
        }),
      ),
    );
    expect(text(withRetry)).toContain('Try again');
    expect(appLink(withRetry)).toBeDefined();

    TestBed.resetTestingModule();
    const closed = await open(
      RETURNED,
      jest.fn().mockReturnValue(of({ state: 'not_completed', order_id: ORDER_ID })),
    );
    expect(text(closed)).not.toContain('Try again');
    expect(appLink(closed)).toBeDefined();
  });

  it('offers it when the payment is taking longer to confirm, but not while it is still being confirmed', async () => {
    const confirming = await open(
      RETURNED,
      jest.fn().mockReturnValue(of({ state: 'confirming', order_id: ORDER_ID })),
    );
    expect(appLink(confirming)).toBeUndefined();

    jest.advanceTimersByTime(CONFIRM_POLL_MS * CONFIRM_MAX_CHECKS);
    confirming.detectChanges();
    expect(text(confirming)).toContain('Still confirming');
    expect(appLink(confirming)).toBeDefined();
  });

  it('is not offered when the server did not name the order (an address it could not verify)', async () => {
    const fixture = await open(RETURNED, jest.fn().mockReturnValue(of({ state: 'unverified' })));

    expect(appLink(fixture)).toBeUndefined();
  });

  it('is not offered on a computer or iPhone, where it could not work', async () => {
    jest
      .spyOn(window.navigator, 'userAgent', 'get')
      .mockReturnValue('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Safari/604.1');
    const fixture = await open(
      RETURNED,
      jest.fn().mockReturnValue(of({ ...PAID, order_id: ORDER_ID })),
    );

    expect(text(fixture)).toContain('Payment received');
    expect(appLink(fixture)).toBeUndefined();
  });
});
