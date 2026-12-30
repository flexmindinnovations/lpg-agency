import { provideRouter } from '@angular/router';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { MessageService } from 'primeng/api';
import { Subject, filter } from 'rxjs';
import { ApiConfiguration, WebSocketService, type InvoiceResponse } from '@lpg/shared/data-access';
import { PERMISSION_CHECKER } from '@lpg/shared/util';
import { FeatureInvoices } from './feature-invoices';

const INVOICE: InvoiceResponse = {
  invoice_id: 'inv-1',
  invoice_number: 'INV-2026-000001',
  tenant_id: 't',
  customer_id: 'c',
  customer_name: 'Asha Rao',
  order_id: 'o',
  order_number: 'ORD-1',
  status: 'issued',
  subtotal: '900.00',
  tax_amount: '45.00',
  total_amount: '945.00',
  amount_paid: '0.00',
  balance_due: '945.00',
  issued_at: '2026-10-01T10:00:00Z',
  lines: [],
  payments: [],
  version: 1,
};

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

describe('FeatureInvoices', () => {
  let component: FeatureInvoices;
  let fixture: ComponentFixture<FeatureInvoices>;
  let http: HttpTestingController;

  beforeEach(async () => {
    const permissions = new Set(['invoices:read', 'invoices:record_payment', 'invoices:issue']);
    await TestBed.configureTestingModule({
      imports: [FeatureInvoices],
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: PERMISSION_CHECKER, useValue: signal({ permissions }) },
        MessageService,
        { provide: WebSocketService, useValue: realtime },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(FeatureInvoices);
    component = fixture.componentInstance;
    http = TestBed.inject(HttpTestingController);
    await fixture.whenStable();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('refreshes the list without a spinner when an invoice is paid', async () => {
    const isList = (req: { url: string }) => req.url.endsWith('/api/v1/invoices');
    const isHeld = (req: { url: string }) => req.url.endsWith('/uninvoiced-orders');
    http.expectOne(isList).flush({ items: [INVOICE], total: 1, page: 1, page_size: 100 });
    http.expectOne(isHeld).flush([]);

    await push('o', 'inv-1');
    expect(component.isLoading()).toBe(false);
    const paid = { ...INVOICE, status: 'paid' as const, balance_due: '0.00' };
    http.expectOne(isList).flush({ items: [paid], total: 1, page: 1, page_size: 100 });
    http.expectOne(isHeld).flush([]);
    expect(component.invoices()).toEqual([paid]);
  });

  it('loads a server page with filters and the invoices on hold', () => {
    const list = http.expectOne((req) => req.url.endsWith('/api/v1/invoices'));
    expect(list.request.params.get('page')).toBe('1');
    expect(list.request.params.get('page_size')).toBe('100');
    list.flush({ items: [INVOICE], total: 1, page: 1, page_size: 100 });
    http.expectOne((req) => req.url.endsWith('/api/v1/invoices/uninvoiced-orders')).flush([]);
    expect(component.invoices()).toEqual([INVOICE]);
  });
});
