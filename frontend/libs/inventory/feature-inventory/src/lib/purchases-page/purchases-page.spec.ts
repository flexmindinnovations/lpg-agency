import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { ActivatedRoute, Router, convertToParamMap, provideRouter } from '@angular/router';
import { MessageService } from 'primeng/api';
import {
  ApiConfiguration,
  NotifyService,
  type VendorBillListItem,
  type VendorBillResponse,
} from '@lpg/shared/data-access';
import { PERMISSION_CHECKER } from '@lpg/shared/util';
import { PurchasesPage } from './purchases-page';

const API = 'http://test/api/v1';

function item(overrides: Partial<VendorBillListItem> = {}): VendorBillListItem {
  return {
    id: 'b-1',
    vendor_id: 'v-1',
    vendor_name: 'Supergas Pune Plant',
    bill_number: 'SG-1',
    bill_date: '2026-12-01',
    due_date: null,
    total: '1180.00',
    paid_total: '0.00',
    balance_due: '1180.00',
    billed_quantity: 10,
    received_quantity: 0,
    is_cancelled: false,
    payment_status: 'unpaid',
    receipt_status: 'none',
    ...overrides,
  };
}

describe('PurchasesPage', () => {
  let fixture: ComponentFixture<PurchasesPage>;
  let http: HttpTestingController;
  const permissions = signal<{ permissions: Set<string> } | null>(null);
  const c = () => fixture.componentInstance as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

  const flushList = (items: VendorBillListItem[], total = items.length) =>
    http
      .expectOne((r) => r.url === `${API}/vendor-bills`)
      .flush({ items, total, skip: 0, limit: 200 });

  async function create(
    granted: string[],
    bills: VendorBillListItem[] = [item()],
    justSaved: string | null = null,
  ): Promise<void> {
    permissions.set({ permissions: new Set(granted) });
    await TestBed.configureTestingModule({
      imports: [PurchasesPage],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideNoopAnimations(),
        provideRouter([]),
        {
          provide: ActivatedRoute,
          useValue: {
            snapshot: { queryParamMap: convertToParamMap(justSaved ? { bill: justSaved } : {}) },
          },
        },
        MessageService,
        { provide: NotifyService, useValue: { success: jest.fn(), warn: jest.fn() } },
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: PERMISSION_CHECKER, useFactory: () => permissions },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(PurchasesPage);
    http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
    flushList(bills);
    if (justSaved) {
      http
        .expectOne(`${API}/vendor-bills/${justSaved}`)
        .flush({ id: justSaved, bill_number: 'SG-2', lines: [], payments: [] });
    }
    http.expectOne((r) => r.url === `${API}/vendors`).flush({ items: [], total: 0 });
    http.expectOne(`${API}/admin/warehouses`).flush([
      { id: 'w-1', name: 'Godown', is_active: true },
      { id: 'w-2', name: 'Old yard', is_active: false },
    ]);
  }

  afterEach(() => http.verify());

  describe('for an accountant', () => {
    beforeEach(() => create(['inventory:read', 'purchases:manage']));

    it('lists the bills and offers recording one', () => {
      expect(
        c()
          ['rows']()
          .map((r: { bill_number: string }) => r.bill_number),
      ).toEqual(['SG-1']);
      expect(c()['canManage']()).toBe(true);
    });

    it('offers only active godowns', () => {
      expect(
        c()
          ['warehouses']()
          .map((w: { id: string }) => w.id),
      ).toEqual(['w-1']);
    });

    it('reads a cancelled bill as cancelled, not as unpaid', () => {
      c()['bills'].set([item({ is_cancelled: true })]);

      expect(c()['rows']()[0].state).toBe('cancelled');
    });

    it('asks the server for what the filters say, and for cancelled bills only when asked', () => {
      c()['vendorId'].set('v-1');
      c()['paymentStatus'].set('unpaid');
      c()['includeCancelled'].set(true);
      c()['onRange']({ from: '2026-12-01', to: '2026-12-31' });

      const req = http.expectOne((r) => r.url === `${API}/vendor-bills`);
      expect(req.request.params.get('vendor_id')).toBe('v-1');
      expect(req.request.params.get('payment_status')).toBe('unpaid');
      expect(req.request.params.get('include_cancelled')).toBe('true');
      expect(req.request.params.get('date_from')).toBe('2026-12-01');
      req.flush({ items: [], total: 0, skip: 0, limit: 200 });

      // A filter that finds nothing still shows the filters, not the "no bills yet" welcome.
      expect(c()['hasBills']()).toBe(true);
      expect(c()['filtered']()).toBe(true);
    });

    it('waits for a pause in typing before searching', () => {
      jest.useFakeTimers();
      c()['onSearch']('s');
      c()['onSearch']('sg-1');
      http.expectNone((r) => r.url === `${API}/vendor-bills`);

      jest.advanceTimersByTime(300);
      const req = http.expectOne((r) => r.url === `${API}/vendor-bills`);
      expect(req.request.params.get('search')).toBe('sg-1');
      req.flush({ items: [], total: 0, skip: 0, limit: 200 });
      jest.useRealTimers();
    });

    it('opens a bill by reading it whole, then shows it', () => {
      c()['open']('b-1');
      http.expectOne(`${API}/vendor-bills/b-1`).flush({ id: 'b-1', lines: [], payments: [] });

      expect(c()['billOpen']()).toBe(true);
      expect(c()['selected']().id).toBe('b-1');
    });

    it('sends "Record bill" to the add page', () => {
      const navigate = jest.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
      c()['openRecord']();

      expect(navigate).toHaveBeenCalledWith(['/purchases/new']);
    });

    it('moves from the bill to its edit page', () => {
      const navigate = jest.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
      c()['openEdit']({ id: 'b-1' } as VendorBillResponse);

      expect(c()['billOpen']()).toBe(false);
      expect(navigate).toHaveBeenCalledWith(['/purchases', 'b-1', 'edit']);
    });
  });

  it('shows the bill just saved on its page, ready for the next step, and clears the address', async () => {
    const navigate = jest.spyOn(Router.prototype, 'navigate').mockResolvedValue(true);
    await create(['inventory:read', 'purchases:manage'], [item()], 'b-2');

    expect(c()['billOpen']()).toBe(true);
    expect(c()['selected']().id).toBe('b-2');
    expect(navigate).toHaveBeenCalledWith([], { queryParams: { bill: null }, replaceUrl: true });
  });

  describe('for someone who can only read', () => {
    beforeEach(() => create(['inventory:read']));

    it('sees the bills but no way to record or change them', () => {
      expect(c()['canManage']()).toBe(false);
      expect(c()['rows']().length).toBe(1);
    });
  });

  it('welcomes an agency with no bills, and tells a reader whom to ask', async () => {
    await create(['inventory:read'], []);
    fixture.detectChanges();

    expect(c()['hasBills']()).toBe(false);
    expect(fixture.nativeElement.textContent).toContain('No vendor bills yet');
    expect(fixture.nativeElement.textContent).toContain('Ask them to record');
  });

  it('says when more bills exist than are shown', async () => {
    permissions.set({ permissions: new Set(['inventory:read']) });
    await create(['inventory:read'], [item()]);
    c()['total'].set(350);
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain('latest 1 of 350');
  });
});
