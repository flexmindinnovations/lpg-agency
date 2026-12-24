import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { MessageService } from 'primeng/api';
import { ApiConfiguration, NotifyService, type VendorBillResponse } from '@lpg/shared/data-access';
import { PERMISSION_CHECKER } from '@lpg/shared/util';
import { BillDrawer } from './bill-drawer';

const API = 'http://test/api/v1';

function bill(overrides: Partial<VendorBillResponse> = {}): VendorBillResponse {
  return {
    id: 'b-1',
    vendor_id: 'v-1',
    vendor_name: 'Supergas Pune Plant',
    bill_number: 'SG-1',
    bill_date: '2026-12-01',
    due_date: null,
    terms: 'CASH',
    notes: null,
    sub_total: '1000.00',
    cgst: '90.00',
    sgst: '90.00',
    igst: '0.00',
    tax_total: '180.00',
    round_off: '0.00',
    total: '1180.00',
    paid_total: '0.00',
    balance_due: '1180.00',
    inter_state: false,
    is_cancelled: false,
    cancel_reason: null,
    cancelled_at: null,
    payment_status: 'unpaid',
    receipt_status: 'none',
    payments: [],
    lines: [
      {
        id: 'l-1',
        line_no: 1,
        cylinder_type_id: 'c-1',
        description: '21 kg Commercial',
        quantity: 10,
        rate: '100.0000',
        amount: '1000.00',
        gst_rate_percent: '18.00',
        hsn_code: '27111900',
        tax: '180.00',
        received_quantity: 0,
        due_quantity: 10,
      },
    ],
    ...overrides,
  } as VendorBillResponse;
}

describe('BillDrawer', () => {
  let fixture: ComponentFixture<BillDrawer>;
  let http: HttpTestingController;
  const notify = { success: jest.fn(), warn: jest.fn() };
  const permissions = signal<{ permissions: Set<string> } | null>(null);
  const changed = jest.fn();
  const c = () => fixture.componentInstance as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

  async function create(granted: string[], value: VendorBillResponse = bill()): Promise<void> {
    permissions.set({ permissions: new Set(granted) });
    notify.success.mockReset();
    notify.warn.mockReset();
    changed.mockReset();
    await TestBed.configureTestingModule({
      imports: [BillDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideNoopAnimations(),
        MessageService,
        { provide: NotifyService, useValue: notify },
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: PERMISSION_CHECKER, useFactory: () => permissions },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(BillDrawer);
    http = TestBed.inject(HttpTestingController);
    fixture.componentRef.setInput('warehouses', [{ id: 'w-1', name: 'Godown', is_active: true }]);
    fixture.componentInstance.changed.subscribe(changed);
    fixture.componentRef.setInput('bill', value);
    fixture.detectChanges();
  }

  /** Opening the drawer asks for receipts no bill has claimed yet. */
  function open(unlinked: unknown[] = []): void {
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    const req = http.expectOne((r) => r.url === `${API}/vendor-bills/unlinked-receipts`);
    req.flush(unlinked);
  }

  afterEach(() => http.verify());

  describe('for an accountant', () => {
    beforeEach(() => create(['inventory:read', 'purchases:manage', 'purchases:pay']));

    it('offers edit, cancel and payment on a fresh bill, but not receiving', () => {
      expect(c()['canEdit']()).toBe(true);
      expect(c()['canCancel']()).toBe(true);
      expect(c()['canPay']()).toBe(true);
      expect(c()['canReceive']()).toBe(false);
    });

    it('locks the contents once stock has arrived, but still lets money and terms move', () => {
      const received = bill({
        receipt_status: 'partial',
        lines: [{ ...bill().lines[0], received_quantity: 4, due_quantity: 6 }],
      });
      fixture.componentRef.setInput('bill', received);

      expect(c()['canEdit']()).toBe(false);
      expect(c()['canCancel']()).toBe(false);
      expect(c()['canPay']()).toBe(true);
    });

    it('locks the contents while a payment counts, and unlocks them when it is voided', () => {
      const payment = { id: 'p-1', amount: '100.00', is_voided: false } as never;
      fixture.componentRef.setInput('bill', bill({ payments: [payment] }));
      expect(c()['canEdit']()).toBe(false);

      fixture.componentRef.setInput(
        'bill',
        bill({ payments: [{ ...(payment as object), is_voided: true } as never] }),
      );
      expect(c()['canEdit']()).toBe(true);
    });

    it('offers nothing on a cancelled bill, and no payment once it is paid', () => {
      fixture.componentRef.setInput('bill', bill({ is_cancelled: true }));
      expect(c()['canEdit']() || c()['canPay']() || c()['canCancel']()).toBe(false);

      fixture.componentRef.setInput('bill', bill({ balance_due: '0.00', payment_status: 'paid' }));
      expect(c()['canPay']()).toBe(false);
    });

    it('records a payment prefilled with the balance, then reports the bill back', () => {
      c()['openPayment']();
      expect(c()['paymentForm'].getRawValue().amount).toBe('1180.00');

      c()['paymentForm'].patchValue({ amount: '500.00', mode: 'upi', reference: ' UTR1 ' });
      c()['submitPayment']();

      const req = http.expectOne(`${API}/vendor-bills/b-1/payments`);
      expect(req.request.body).toMatchObject({ amount: '500.00', mode: 'upi', reference: 'UTR1' });
      const after = bill({ paid_total: '500.00', balance_due: '680.00' });
      req.flush(after);

      expect(changed).toHaveBeenCalledWith(after);
      expect(notify.success).toHaveBeenCalledWith('Payment recorded.');
      expect(c()['dialog']()).toBeNull();
    });

    it('refuses an amount that is not money before calling the server', () => {
      c()['openPayment']();
      c()['paymentForm'].patchValue({ amount: '12.345' });
      c()['submitPayment']();

      expect(c()['paymentForm'].controls.amount.invalid).toBe(true);
      http.expectNone(`${API}/vendor-bills/b-1/payments`);
    });

    it('cancels with a reason', () => {
      c()['open']('cancel');
      c()['cancelForm'].patchValue({ reason: 'Entered twice' });
      c()['submitCancel']();

      const req = http.expectOne(`${API}/vendor-bills/b-1/cancel`);
      expect(req.request.body).toEqual({ reason: 'Entered twice' });
      req.flush(bill({ is_cancelled: true }));
      expect(changed).toHaveBeenCalled();
    });

    it('changes the terms', () => {
      c()['openTerms']();
      c()['termsForm'].patchValue({ terms: 'NET15' });
      c()['submitTerms']();

      const req = http.expectOne(`${API}/vendor-bills/b-1/terms`);
      expect(req.request.method).toBe('PATCH');
      expect(req.request.body).toMatchObject({ terms: 'NET15', due_date: null });
      req.flush(bill({ terms: 'NET15' }));
    });

    it('does not let an accountant void a payment', () => {
      const withPayment = bill({
        payments: [{ id: 'p-1', amount: '100.00', is_voided: false } as never],
      });
      fixture.componentRef.setInput('bill', withPayment);
      const fields = c()
        ['paymentColumns']()
        .map((col: { field: string }) => col.field);

      expect(fields).not.toContain('actions');
    });

    it('offers the receipts that arrived before the bill, and links one to the line with room', () => {
      const early = {
        id: 'r-1',
        cylinder_type_id: 'c-1',
        quantity_received: 6,
        grn_number: 'GRN-1',
      };
      open([early]);
      expect(c()['unlinked']()).toEqual([early]);

      c()['link'](early);
      const req = http.expectOne(`${API}/goods-receipt-notes/r-1/link-bill-line`);
      expect(req.request.body).toEqual({ vendor_bill_line_id: 'l-1' });
      req.flush({});
      http.expectOne(`${API}/vendor-bills/b-1`).flush(bill());
      expect(changed).toHaveBeenCalled();
    });

    it('says so when no line has room for a receipt', () => {
      open([]);
      c()['link']({ id: 'r-2', cylinder_type_id: 'c-1', quantity_received: 11 });

      expect(notify.warn).toHaveBeenCalled();
      http.expectNone(`${API}/goods-receipt-notes/r-2/link-bill-line`);
    });
  });

  describe('for an admin', () => {
    beforeEach(() => create(['inventory:read', 'purchases:manage', 'tenant:configure']));

    it('voids a counted payment only with a reason', () => {
      const payment = { id: 'p-1', amount: '100.00', is_voided: false };
      fixture.componentRef.setInput('bill', bill({ payments: [payment as never] }));
      const actions = c()
        ['paymentColumns']()
        .find((col: { field: string }) => col.field === 'actions');
      expect(actions).toBeDefined();

      c()['voiding'].set(payment);
      c()['submitVoid']();
      http.expectNone(`${API}/vendor-bills/b-1/payments/p-1/void`);

      c()['reasonForm'].patchValue({ reason: 'Wrong bill' });
      c()['submitVoid']();
      const req = http.expectOne(`${API}/vendor-bills/b-1/payments/p-1/void`);
      expect(req.request.body).toEqual({ reason: 'Wrong bill' });
      req.flush(bill());
    });
  });

  describe('for warehouse staff', () => {
    beforeEach(() => create(['inventory:read', 'inventory:load']));

    it('receives stock but changes nothing else, and is not offered unlinked receipts', () => {
      expect(c()['canReceive']()).toBe(true);
      expect(c()['canEdit']() || c()['canPay']() || c()['canCancel']()).toBe(false);

      fixture.componentRef.setInput('visible', true);
      fixture.detectChanges();
      http.expectNone((r) => r.url.endsWith('/unlinked-receipts'));
    });

    it('books one receipt per line, prefilled with what is still due', () => {
      c()['openReceive']();
      expect(c()['receiveForm'].getRawValue()).toMatchObject({
        warehouseId: 'w-1',
        quantities: [10],
      });

      c()['receiveForm'].patchValue({ challan: ' CH-9 ' });
      c()['receiveForm'].controls.quantities.at(0).setValue(6);
      c()['submitReceive']();

      const req = http.expectOne(`${API}/warehouses/w-1/goods-receipt-notes`);
      expect(req.request.body).toMatchObject({
        cylinder_type_id: 'c-1',
        quantity_received: 6,
        vendor_bill_line_id: 'l-1',
        challan_number: 'CH-9',
      });
      req.flush({});
      http.expectOne(`${API}/vendor-bills/b-1`).flush(bill({ receipt_status: 'partial' }));
      expect(changed).toHaveBeenCalled();
    });

    it('will not receive more than is due, or nothing at all', () => {
      c()['openReceive']();
      c()['receiveForm'].controls.quantities.at(0).setValue(11);
      c()['submitReceive']();
      expect(c()['receiveForm'].invalid).toBe(true);
      http.expectNone(`${API}/warehouses/w-1/goods-receipt-notes`);

      c()['receiveForm'].controls.quantities.at(0).setValue(0);
      c()['submitReceive']();
      expect(notify.warn).toHaveBeenCalled();
      http.expectNone(`${API}/warehouses/w-1/goods-receipt-notes`);
    });
  });
});
