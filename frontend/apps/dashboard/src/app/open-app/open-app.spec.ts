import { TestBed } from '@angular/core/testing';
import { Meta } from '@angular/platform-browser';
import { ActivatedRoute, convertToParamMap } from '@angular/router';
import { CUSTOMER_APP_PACKAGE, customerAppIntentUrl, isOrderId } from './customer-app-link';
import { OpenAppPage } from './open-app';

const ORDER = 'b2f3c9e0-0000-4000-8000-000000000001';

async function open(orderId: string | null, userAgent: string) {
  const original = Object.getOwnPropertyDescriptor(window.navigator, 'userAgent');
  Object.defineProperty(window.navigator, 'userAgent', { value: userAgent, configurable: true });
  try {
    await TestBed.configureTestingModule({
      imports: [OpenAppPage],
      providers: [
        {
          provide: ActivatedRoute,
          useValue: {
            snapshot: { paramMap: convertToParamMap(orderId === null ? {} : { orderId }) },
          },
        },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(OpenAppPage);
    fixture.detectChanges();
    return fixture;
  } finally {
    if (original) Object.defineProperty(window.navigator, 'userAgent', original);
  }
}

const ANDROID = 'Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/126.0 Mobile Safari/537.36';
const DESKTOP = 'Mozilla/5.0 (X11; Linux x86_64) Chrome/126.0 Safari/537.36';

describe('customer-app-link', () => {
  it('accepts an order id and nothing that could break out of the address', () => {
    expect(isOrderId(ORDER)).toBe(true);
    for (const bad of ['', null, undefined, 'a;b', 'a/b', 'a b', 'x'.repeat(65), '<s>']) {
      expect(isOrderId(bad)).toBe(false);
    }
  });

  it('can ask the browser to show the page that explains the app when it is not installed', () => {
    const url = customerAppIntentUrl('lpg.example.com', ORDER, true);

    expect(url).toBe(
      `intent://lpg.example.com/app/orders/${ORDER}#Intent;scheme=https;package=${CUSTOMER_APP_PACKAGE};` +
        `S.browser_fallback_url=${encodeURIComponent(`https://lpg.example.com/app/orders/${ORDER}`)};end`,
    );
  });

  it('builds the intent address for the customer app and this order', () => {
    expect(customerAppIntentUrl('lpg.example.com', ORDER)).toBe(
      `intent://lpg.example.com/app/orders/${ORDER}#Intent;scheme=https;package=${CUSTOMER_APP_PACKAGE};end`,
    );
  });
});

describe('OpenAppPage', () => {
  it('tells the person to open it in the app, with no order details', async () => {
    const fixture = await open(ORDER, DESKTOP);
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';

    expect(text).toContain('Open this in the LPG Customer app');
    expect(text).toContain('Ask your gas agency to send it to you');
    expect(text).not.toContain(ORDER);
  });

  it('offers "Open the app" on Android, as an intent address for this order', async () => {
    const fixture = await open(ORDER, ANDROID);
    const link = (fixture.nativeElement as HTMLElement).querySelector('a');

    expect(link?.textContent).toContain('Open the app');
    expect(link?.getAttribute('href')).toBe(
      `intent://${window.location.host}/app/orders/${ORDER}#Intent;scheme=https;package=${CUSTOMER_APP_PACKAGE};end`,
    );
  });

  it('offers no button on a computer', async () => {
    const fixture = await open(ORDER, DESKTOP);
    expect((fixture.nativeElement as HTMLElement).querySelector('a')).toBeNull();
  });

  it('offers no button for an address that is not an order id', async () => {
    const fixture = await open('a;b', ANDROID);
    expect((fixture.nativeElement as HTMLElement).querySelector('a')).toBeNull();
  });

  it('keeps itself out of search engines, and puts that back when it closes', async () => {
    const fixture = await open(ORDER, DESKTOP);
    const meta = TestBed.inject(Meta);
    expect(meta.getTag('name="robots"')?.content).toBe('noindex');

    fixture.destroy();
    expect(meta.getTag('name="robots"')).toBeNull();
  });
});
