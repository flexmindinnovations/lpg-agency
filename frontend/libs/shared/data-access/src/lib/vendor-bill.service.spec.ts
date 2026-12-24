import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ApiConfiguration } from './generated/api-configuration';
import { VendorBillService } from './vendor-bill.service';

describe('VendorBillService', () => {
  let service: VendorBillService;
  let http: HttpTestingController;
  const root = 'https://api.test/api/v1';

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'https://api.test' } },
      ],
    });
    service = TestBed.inject(VendorBillService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('sends only the filters that were set, and asks for cancelled bills only on request', () => {
    service
      .listBills({ search: 'sg-1', paymentStatus: 'unpaid', includeCancelled: true })
      .subscribe();
    const set = http.expectOne((r) => r.url === `${root}/vendor-bills`);
    expect(set.request.params.get('search')).toBe('sg-1');
    expect(set.request.params.get('payment_status')).toBe('unpaid');
    expect(set.request.params.get('include_cancelled')).toBe('true');
    expect(set.request.params.has('vendor_id')).toBe(false);
    set.flush({ items: [], total: 0, skip: 0, limit: 50 });

    service.listBills({ search: '', includeCancelled: false }).subscribe();
    const blank = http.expectOne((r) => r.url === `${root}/vendor-bills`);
    expect(blank.request.params.keys()).toEqual([]);
    blank.flush({ items: [], total: 0, skip: 0, limit: 50 });
  });

  it('records, rewrites and reads a bill and returns the whole bill', () => {
    const bill = { id: 'b-1', bill_number: 'SG-1' };
    const body = { vendor_id: 'v-1', bill_number: 'SG-1', bill_date: '2026-12-01', lines: [] };
    const results: unknown[] = [];

    service.recordBill(body).subscribe((b) => results.push(b));
    const created = http.expectOne(`${root}/vendor-bills`);
    expect(created.request.method).toBe('POST');
    created.flush(bill);

    service.updateBill('b-1', body).subscribe((b) => results.push(b));
    const rewritten = http.expectOne(`${root}/vendor-bills/b-1`);
    expect(rewritten.request.method).toBe('PUT');
    rewritten.flush(bill);

    service.getBill('b-1').subscribe((b) => results.push(b));
    http.expectOne(`${root}/vendor-bills/b-1`).flush(bill);

    expect(results).toEqual([bill, bill, bill]);
  });

  it('changes terms, cancels with a reason, pays and voids a payment', () => {
    service.updateTerms('b-1', { terms: 'NET15' }).subscribe();
    const terms = http.expectOne(`${root}/vendor-bills/b-1/terms`);
    expect(terms.request.method).toBe('PATCH');
    terms.flush({});

    service.cancelBill('b-1', 'Entered twice').subscribe();
    const cancel = http.expectOne(`${root}/vendor-bills/b-1/cancel`);
    expect(cancel.request.body).toEqual({ reason: 'Entered twice' });
    cancel.flush({});

    service
      .recordPayment('b-1', { amount: '100.00', paid_on: '2026-12-02', mode: 'upi' })
      .subscribe();
    const pay = http.expectOne(`${root}/vendor-bills/b-1/payments`);
    expect(pay.request.body.mode).toBe('upi');
    pay.flush({});

    service.voidPayment('b-1', 'p-1', 'Typo').subscribe();
    const voided = http.expectOne(`${root}/vendor-bills/b-1/payments/p-1/void`);
    expect(voided.request.body).toEqual({ reason: 'Typo' });
    voided.flush({});
  });

  it('lists receipts no bill has claimed, links one to a line and reads the input GST', () => {
    const results: unknown[] = [];
    service.unlinkedReceipts('v-1', 'c-1').subscribe((r) => results.push(r));
    const open = http.expectOne((r) => r.url === `${root}/vendor-bills/unlinked-receipts`);
    expect(open.request.params.get('vendor_id')).toBe('v-1');
    expect(open.request.params.get('cylinder_type_id')).toBe('c-1');
    open.flush([{ id: 'r-1' }]);
    expect(results).toEqual([[{ id: 'r-1' }]]);

    service.linkReceipt('r-1', 'l-1').subscribe();
    const link = http.expectOne(`${root}/goods-receipt-notes/r-1/link-bill-line`);
    expect(link.request.body).toEqual({ vendor_bill_line_id: 'l-1' });
    link.flush({});

    service.inputGst('2026-12-01', '2026-12-31').subscribe();
    const gst = http.expectOne((r) => r.url === `${root}/vendor-bills/input-gst`);
    expect(gst.request.params.get('date_from')).toBe('2026-12-01');
    gst.flush({ items: [], tax_total: '0.00', taxable_value: '0.00' });
  });
});
