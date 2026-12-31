import { ComponentFixture, TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { MessageService } from 'primeng/api';
import { Subject, filter } from 'rxjs';
import {
  ApiConfiguration,
  PrintingService,
  WebSocketService,
  type InvoiceResponse,
} from '@lpg/shared/data-access';
import { PERMISSION_CHECKER } from '@lpg/shared/util';
import { InvoiceDetailDrawer } from './invoice-detail-drawer';
import { invoiceStatusLabel } from './invoice-status';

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

describe('InvoiceDetailDrawer', () => {
  let component: InvoiceDetailDrawer;
  let fixture: ComponentFixture<InvoiceDetailDrawer>;
  let http: HttpTestingController;

  beforeEach(async () => {
    const permissions = new Set(['invoices:read', 'invoices:record_payment', 'invoices:issue']);
    await TestBed.configureTestingModule({
      imports: [InvoiceDetailDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: PERMISSION_CHECKER, useValue: signal({ permissions }) },
        MessageService,
        { provide: WebSocketService, useValue: realtime },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(InvoiceDetailDrawer);
    component = fixture.componentInstance;
    http = TestBed.inject(HttpTestingController);
    await fixture.whenStable();
  });

  it('reloads the open invoice when its order is paid online', async () => {
    const updated: InvoiceResponse[] = [];
    component.invoiceUpdated.subscribe((invoice) => updated.push(invoice));
    component.invoice.set(INVOICE);
    await fixture.whenStable();
    http.expectOne((req) => req.url.endsWith('/credit-notes')).flush([]);

    await push('another-order', 'another-invoice');
    http.expectNone((req) => req.url.endsWith('/api/v1/invoices/inv-1'));

    await push('o');
    const paid = { ...INVOICE, status: 'paid' as const, balance_due: '0.00' };
    http.expectOne((req) => req.url.endsWith('/api/v1/invoices/inv-1')).flush(paid);
    http.expectOne((req) => req.url.endsWith('/credit-notes')).flush([]);

    expect(component.invoice()).toEqual(paid);
    expect(updated).toEqual([paid]);
  });

  it('loads the credit notes of the invoice it opens', async () => {
    component.invoice.set(INVOICE);
    await fixture.whenStable();
    http.expectOne((req) => req.url.endsWith('/api/v1/invoices/inv-1/credit-notes')).flush([]);
  });

  it('requires a reference for a cheque payment', () => {
    component.invoice.set(INVOICE);
    component.openPaymentDrawer();
    const form = component.paymentForm;
    expect(form.controls.amount.value).toBe('945.00');
    form.controls.method.setValue('cheque');
    expect(form.controls.reference.hasError('required')).toBe(true);
    form.controls.reference.setValue('000451');
    expect(form.valid).toBe(true);
  });

  it('keeps every action in one footer below the scrolling details', async () => {
    component.invoice.set(INVOICE);
    await fixture.whenStable();
    http.expectOne((req) => req.url.endsWith('/credit-notes')).flush([]);

    const body = document.querySelector('.detail-view');
    expect(body?.querySelector('.detail-view__fields .modal-actions')).toBeNull();
    const footers = body?.querySelectorAll(':scope > .modal-actions') ?? [];
    expect(footers).toHaveLength(1);
    const labels = Array.from(footers[0].querySelectorAll('button'), (button) =>
      button.textContent?.trim(),
    );
    expect(labels).toEqual([
      'Pay by UPI QR',
      'Send payment link',
      'Print Thermal',
      'Print PDF',
      'Download PDF',
      'Send to customer',
      'Record payment',
    ]);
  });

  it('downloads the PDF under the invoice number and the time', async () => {
    const download = jest
      .spyOn(TestBed.inject(PrintingService), 'download')
      .mockImplementation(() => undefined);
    component.invoice.set(INVOICE);

    // eslint-disable-next-line @typescript-eslint/no-explicit-any -- protected member under test
    (component as any).downloadPdf();
    http
      .expectOne((req) => req.url.endsWith('/api/v1/print-jobs/document'))
      .flush(new Blob(['%PDF']));

    expect(download).toHaveBeenCalledWith(
      expect.any(Blob),
      expect.stringMatching(/^INV-2026-000001_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.pdf$/),
    );
  });

  it('calls an issued invoice unpaid', () => {
    expect(invoiceStatusLabel('issued')).toBe('Unpaid');
    expect(invoiceStatusLabel('partially_paid')).toBe('Partially paid');
  });
});
