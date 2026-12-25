import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { Router, provideRouter } from '@angular/router';
import { MessageService } from 'primeng/api';
import {
  ApiConfiguration,
  NotifyService,
  type ExpenseSummaryResponse,
  type LedgerEntryResponse,
} from '@lpg/shared/data-access';
import { PERMISSION_CHECKER, toIsoDate } from '@lpg/shared/util';
import { ExpensesPage } from './expenses-page';

const API = 'http://test/api/v1';

function entry(overrides: Partial<LedgerEntryResponse> = {}): LedgerEntryResponse {
  return {
    source: 'expense',
    id: 'e-1',
    entry_date: '2026-12-20',
    amount: '1250.00',
    mode: 'cash',
    category_id: 'c-1',
    category_name: 'Fuel',
    paid_to: 'Sharma Petrol Pump',
    reference: null,
    notes: null,
    vehicle_id: null,
    vehicle_registration: null,
    route_id: null,
    vendor_bill_id: null,
    bill_number: null,
    is_voided: false,
    void_reason: null,
    ...overrides,
  };
}

function summary(overrides: Partial<ExpenseSummaryResponse> = {}): ExpenseSummaryResponse {
  return {
    date_from: '2026-12-01',
    date_to: '2026-12-24',
    total: '19900.00',
    expenses_total: '19500.00',
    vendor_purchases_total: '400.00',
    vendor_payment_count: 2,
    vendor_purchases_included: true,
    by_category: [{ category_id: 'c-1', name: 'Fuel', total: '19500.00', count: 3 }],
    by_vehicle: [],
    ...overrides,
  };
}

function firstOfMonth(): string {
  const now = new Date();
  return toIsoDate(new Date(now.getFullYear(), now.getMonth(), 1)) as string;
}

describe('ExpensesPage', () => {
  let fixture: ComponentFixture<ExpensesPage>;
  let http: HttpTestingController;
  const permissions = signal<{ permissions: Set<string> } | null>(null);
  const c = () => fixture.componentInstance as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

  async function create(
    granted: string[],
    entries: LedgerEntryResponse[] = [entry()],
    sum: ExpenseSummaryResponse | null = summary(),
  ): Promise<void> {
    permissions.set({ permissions: new Set(granted) });
    await TestBed.configureTestingModule({
      imports: [ExpensesPage],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideNoopAnimations(),
        provideRouter([]),
        MessageService,
        { provide: NotifyService, useValue: { success: jest.fn(), warn: jest.fn() } },
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: PERMISSION_CHECKER, useFactory: () => permissions },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(ExpensesPage);
    http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
    http
      .expectOne((r) => r.url === `${API}/expenses`)
      .flush({ items: entries, total: entries.length, skip: 0, limit: 200 });
    if (sum) http.expectOne((r) => r.url === `${API}/expenses/summary`).flush(sum);
    http.expectOne(`${API}/expense-categories`).flush([
      { id: 'c-1', name: 'Fuel', is_active: true },
      { id: 'c-2', name: 'Rent', is_active: true },
    ]);
    if (granted.includes('vehicles:read')) {
      http
        .expectOne((r) => r.url === `${API}/vehicles`)
        .flush({
          items: [{ id: 'v-1', registration_number: 'MH12AB1234' }],
          page: 1,
          page_size: 200,
          total: 1,
        });
    }
  }

  afterEach(() => http.verify());

  describe('for an accountant', () => {
    beforeEach(() => create(['expenses:read', 'expenses:manage']));

    it('lists the expenses and offers adding one, but not voiding', () => {
      expect(
        c()
          ['rows']()
          .map((r: { label: string }) => r.label),
      ).toEqual(['Fuel']);
      expect(c()['canManage']()).toBe(true);
      expect(c()['canVoid']()).toBe(false);
    });

    it('starts on this month, and that is not a filter', () => {
      expect(c()['range']().from).toBe(firstOfMonth());
      expect(c()['filtered']()).toBe(false);
    });

    it('shows the spend of the chosen dates in cards, with vendor purchases', () => {
      fixture.detectChanges();
      const text = (fixture.nativeElement as HTMLElement).textContent ?? '';

      expect(text).toContain('Total spent');
      expect(text).toContain('Vendor purchases');
      expect(text).toContain('2 payments to vendors');
      expect(text).toContain('By category');
      expect(text).not.toContain('By vehicle');
    });

    it('reads a payment to a vendor as vendor purchases, and a voided expense as voided', () => {
      c()['entries'].set([
        entry({ id: 'p-1', source: 'vendor_payment', category_id: null, category_name: null }),
        entry({ id: 'e-2', is_voided: true }),
        entry({ id: 'e-3' }),
      ]);

      expect(
        c()
          ['rows']()
          .map((r: { label: string; state: string }) => [r.label, r.state]),
      ).toEqual([
        ['Vendor purchases', 'vendor_payment'],
        ['Fuel', 'voided'],
        ['Fuel', 'expense'],
      ]);
    });

    it('has Change on a counted expense, never on a vendor payment or a voided one', () => {
      const actions = (c()['columns']() as { field: string; cellRendererParams?: any }[]) // eslint-disable-line @typescript-eslint/no-explicit-any
        .find((column) => column.field === 'actions')?.cellRendererParams.actions as {
        text: string;
        visible: (row: unknown) => boolean;
      }[];
      const change = actions.find((a) => a.text === 'Change');
      const row = (state: string) => ({ state });

      expect(change?.visible(row('expense'))).toBe(true);
      expect(change?.visible(row('voided'))).toBe(false);
      expect(change?.visible(row('vendor_payment'))).toBe(false);
      expect(actions.find((a) => a.text === 'Void')?.visible(row('expense'))).toBe(false);
    });

    it('asks the server for what the filters say, and for voided ones only when asked', () => {
      c()['categoryId'].set('c-1');
      c()['mode'].set('upi');
      c()['reload']();

      const req = http.expectOne((r) => r.url === `${API}/expenses`);
      expect(req.request.params.get('category_id')).toBe('c-1');
      expect(req.request.params.get('mode')).toBe('upi');
      expect(req.request.params.get('include_voided')).toBe('false');
      expect(c()['filtered']()).toBe(true);
      req.flush({ items: [], total: 0, skip: 0, limit: 200 });
      http.expectOne((r) => r.url === `${API}/expenses/summary`).flush(summary());
    });

    it('opens a vendor payment on its bill and an expense in its details', () => {
      const navigate = jest.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);

      c()['open'](c()['rows']()[0]);
      http.expectOne(`${API}/expenses/e-1`).flush({ id: 'e-1', category_name: 'Fuel' });
      expect(c()['detailOpen']()).toBe(true);
      expect(c()['selected']().id).toBe('e-1');

      c()['open']({ ...c()['rows']()[0], source: 'vendor_payment', vendor_bill_id: 'b-9' });
      expect(navigate).toHaveBeenCalledWith(['/purchases'], { queryParams: { bill: 'b-9' } });
    });

    it('asks for no summary when the dates are cleared or run past a year', () => {
      c()['onRange']({ from: null, to: null });
      http
        .expectOne((r) => r.url === `${API}/expenses`)
        .flush({ items: [], total: 0, skip: 0, limit: 200 });
      expect(c()['summary']()).toBeNull();

      c()['onRange']({ from: '2024-01-01', to: '2026-12-01' });
      http
        .expectOne((r) => r.url === `${API}/expenses`)
        .flush({ items: [], total: 0, skip: 0, limit: 200 });
      expect(c()['summary']()).toBeNull();
    });

    it('leaves the vendor line out when Purchases is off', () => {
      c()['summary'].set(summary({ vendor_purchases_included: false }));
      fixture.detectChanges();

      expect((fixture.nativeElement as HTMLElement).textContent).not.toContain('Vendor purchases');
    });
  });

  it('lets an admin void, and offers the vehicle filter to someone who may see vehicles', async () => {
    await create(['expenses:read', 'expenses:manage', 'tenant:configure', 'vehicles:read']);

    expect(c()['canVoid']()).toBe(true);
    expect(
      c()
        ['vehicles']()
        .map((v: { id: string }) => v.id),
    ).toEqual(['v-1']);
  });

  it('is read-only for a manager, and does not ask for vehicles', async () => {
    await create(['expenses:read']);

    expect(c()['canManage']()).toBe(false);
    expect(c()['canVoid']()).toBe(false);
    expect(c()['vehicles']()).toEqual([]);
  });

  it('explains an empty page, with a way to start for someone who can add', async () => {
    await create(['expenses:read', 'expenses:manage'], [], summary({ by_category: [] }));
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('No expenses yet');
    expect(text).toContain('Add expense');
  });
});
