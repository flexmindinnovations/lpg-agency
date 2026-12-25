import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import {
  ApiConfiguration,
  NotifyService,
  type ExpenseCategoryResponse,
  type ExpenseResponse,
  type VehicleResponse,
} from '@lpg/shared/data-access';
import { PERMISSION_CHECKER, toIsoDate } from '@lpg/shared/util';
import { ExpenseFormDrawer } from './expense-form-drawer';

const API = 'http://test/api/v1';
const TODAY = toIsoDate(new Date()) as string;

const categories: ExpenseCategoryResponse[] = [
  { id: 'c-1', name: 'Fuel', is_active: true },
  { id: 'c-2', name: 'Tea', is_active: false },
];
const vehicles = [
  { id: 'v-1', registration_number: 'MH12AB1234' },
  { id: 'v-2', registration_number: 'MH12ZZ9999' },
] as VehicleResponse[];

function saved(overrides: Partial<ExpenseResponse> = {}): ExpenseResponse {
  return {
    id: 'e-1',
    expense_date: TODAY,
    category_id: 'c-1',
    category_name: 'Fuel',
    amount: '1250.00',
    mode: 'cash',
    paid_to: null,
    reference: null,
    notes: null,
    vehicle_id: null,
    vehicle_registration: null,
    route_id: null,
    route_date: null,
    bill_ref: null,
    bill_url: null,
    recorded_by: 'u-1',
    is_voided: false,
    voided_at: null,
    voided_by: null,
    void_reason: null,
    ...overrides,
  };
}

describe('ExpenseFormDrawer', () => {
  let fixture: ComponentFixture<ExpenseFormDrawer>;
  let http: HttpTestingController;
  const notify = { success: jest.fn(), warn: jest.fn() };
  const permissions = signal<{ permissions: Set<string> } | null>(null);
  const c = () => fixture.componentInstance as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

  const flushTrips = (items: unknown[] = []) =>
    http.expectOne((r) => r.url === `${API}/routes`).flush({ items, total: items.length });

  async function create(granted: string[], expense: ExpenseResponse | null = null): Promise<void> {
    permissions.set({ permissions: new Set(granted) });
    await TestBed.configureTestingModule({
      imports: [ExpenseFormDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideNoopAnimations(),
        { provide: NotifyService, useValue: notify },
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: PERMISSION_CHECKER, useFactory: () => permissions },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(ExpenseFormDrawer);
    http = TestBed.inject(HttpTestingController);
    fixture.componentRef.setInput('categories', categories);
    fixture.componentRef.setInput('vehicles', vehicles);
    fixture.componentRef.setInput('expense', expense);
    fixture.detectChanges();
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
  }

  afterEach(() => {
    http.verify();
    jest.clearAllMocks();
  });

  describe('adding an expense', () => {
    beforeEach(() => create(['expenses:manage']));

    it('starts blank, dated today, paid in cash', () => {
      const v = c()['form'].getRawValue();

      expect(toIsoDate(v.expenseDate)).toBe(TODAY);
      expect(v.mode).toBe('cash');
      expect(v.amount).toBe('');
    });

    it('offers only categories that are switched on', () => {
      expect(
        c()
          ['categoryOptions']()
          .map((x: { id: string }) => x.id),
      ).toEqual(['c-1']);
    });

    it('does not offer vehicle or trip to someone who may not see them', () => {
      expect(c()['canPickVehicle']()).toBe(false);
      expect(c()['canPickTrip']()).toBe(false);
    });

    it('refuses a missing category, and an amount that is not above zero', () => {
      const form = c()['form'];
      form.patchValue({ amount: '0' });
      expect(form.controls.categoryId.errors).toEqual({ required: true });
      expect(form.controls.amount.errors).toEqual({ min: true });
      form.patchValue({ amount: '10.505' });
      expect(form.controls.amount.errors?.['pattern']).toBeTruthy();
      form.patchValue({ amount: '1500.50' });
      expect(form.controls.amount.valid).toBe(true);
    });

    it('does not save an invalid form', () => {
      c()['submit']();

      http.expectNone(`${API}/expenses`);
      expect(c()['form'].controls.categoryId.touched).toBe(true);
    });

    it('saves with trimmed text, blanks as nothing, and reports the saved expense', () => {
      const reported: ExpenseResponse[] = [];
      fixture.componentInstance.saved.subscribe((e) => reported.push(e));
      c()['form'].patchValue({
        categoryId: 'c-1',
        amount: '1250.00',
        mode: 'upi',
        paidTo: '  Sharma Pump ',
        reference: '  ',
        notes: ' diesel ',
      });

      c()['submit']();
      const req = http.expectOne(`${API}/expenses`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({
        expense_date: TODAY,
        category_id: 'c-1',
        amount: '1250.00',
        mode: 'upi',
        paid_to: 'Sharma Pump',
        reference: null,
        notes: 'diesel',
        vehicle_id: null,
        route_id: null,
        bill_ref: null,
      });
      req.flush(saved());

      expect(notify.success).toHaveBeenCalledWith('Expense added.');
      expect(fixture.componentInstance.visible()).toBe(false);
      expect(reported).toHaveLength(1);
    });

    it('can be tried again after the server refuses', () => {
      c()['form'].patchValue({ categoryId: 'c-1', amount: '10' });

      c()['submit']();
      http
        .expectOne(`${API}/expenses`)
        .flush({ detail: 'no' }, { status: 422, statusText: 'Unprocessable' });

      expect(c()['busy']()).toBe(false);
      expect(fixture.componentInstance.visible()).toBe(true);
    });

    it('limits the date to 90 days back, and says so', () => {
      const earliest = c()['earliest']() as Date;
      const days = Math.round((Date.now() - earliest.getTime()) / 86_400_000);

      expect(days).toBe(90);
      expect(c()['dateHint']()).toContain('90 days');
    });
  });

  it('lets an admin date an expense any time back', async () => {
    await create(['expenses:manage', 'tenant:configure']);

    expect(c()['earliest']()).toBeNull();
    expect(c()['dateHint']()).toBe('');
  });

  describe('changing an expense', () => {
    const existing = saved({
      amount: '900.00',
      category_id: 'c-2',
      paid_to: 'Tea stall',
      vehicle_id: 'v-1',
    });

    beforeEach(() => create(['expenses:manage', 'vehicles:read'], existing));

    it('starts from the expense, and keeps its switched-off category on offer', () => {
      const v = c()['form'].getRawValue();

      expect(v.amount).toBe('900.00');
      expect(v.categoryId).toBe('c-2');
      expect(v.vehicleId).toBe('v-1');
      expect(
        c()
          ['categoryOptions']()
          .map((x: { id: string }) => x.id),
      ).toEqual(['c-1', 'c-2']);
    });

    it('saves over the same expense', () => {
      c()['form'].patchValue({ amount: '950.00' });

      c()['submit']();
      const req = http.expectOne(`${API}/expenses/e-1`);
      expect(req.request.method).toBe('PUT');
      expect(req.request.body.amount).toBe('950.00');
      req.flush(saved({ amount: '950.00' }));

      expect(notify.success).toHaveBeenCalledWith('Expense changed.');
    });
  });

  describe('the bill photo', () => {
    const file = new File(['x'], 'bill.jpg', { type: 'image/jpeg' });
    const withBill = saved({
      bill_ref: 'tenant/t/expense-bills/a_bill.jpg',
      bill_url: 'http://test/files/view?key=a',
    });

    async function fill(): Promise<void> {
      c()['form'].patchValue({ categoryId: 'c-1', amount: '100.00' });
    }

    it('uploads the photo and saves the expense with its reference', async () => {
      await create(['expenses:manage']);
      await fill();

      c()
        ['billUploader'](file)
        .subscribe((r: { blobRef: string }) => c()['billRef'].set(r.blobRef));
      const upload = http.expectOne(`${API}/expenses/bills`);
      expect(upload.request.method).toBe('POST');
      expect(upload.request.body.get('file')).toBeTruthy();
      upload.flush({ bill_ref: 'tenant/t/expense-bills/n_bill.jpg' });
      c()['submit']();

      expect(http.expectOne(`${API}/expenses`).request.body.bill_ref).toBe(
        'tenant/t/expense-bills/n_bill.jpg',
      );
    });

    it('sends no bill when none was added', async () => {
      await create(['expenses:manage']);
      await fill();

      c()['submit']();

      expect(http.expectOne(`${API}/expenses`).request.body.bill_ref).toBeNull();
    });

    it('keeps the bill an expense already has when it is changed', async () => {
      await create(['expenses:manage'], withBill);

      expect(c()['currentBillUrl']()).toBe('http://test/files/view?key=a');
      c()['submit']();

      expect(http.expectOne(`${API}/expenses/e-1`).request.body.bill_ref).toBe(
        'tenant/t/expense-bills/a_bill.jpg',
      );
    });

    it('removes the bill when asked, and offers the upload again', async () => {
      await create(['expenses:manage'], withBill);

      c()['removeBill']();
      c()['submit']();

      expect(c()['currentBillUrl']()).toBeNull();
      expect(http.expectOne(`${API}/expenses/e-1`).request.body.bill_ref).toBeNull();
    });
  });

  describe('linking a trip', () => {
    const trips = [
      { id: 't-1', vehicle_id: 'v-1', status: 'in_progress' },
      { id: 't-2', vehicle_id: 'v-2', status: 'completed' },
    ];

    beforeEach(async () => {
      await create(['expenses:manage', 'vehicles:read', 'routes:read']);
      flushTrips(trips);
    });

    it('asks for the trips on the expense date and names each by its vehicle and state', () => {
      expect(c()['tripOptions']()).toEqual([
        { value: 't-1', label: 'MH12AB1234 · In progress' },
        { value: 't-2', label: 'MH12ZZ9999 · Completed' },
      ]);
    });

    it('asks again when the date changes', () => {
      const other = new Date(2026, 11, 1);
      c()['form'].controls.expenseDate.setValue(other);

      const req = http.expectOne((r) => r.url === `${API}/routes`);
      expect(req.request.params.get('date_from')).toBe('2026-12-01');
      expect(req.request.params.get('date_to')).toBe('2026-12-01');
      req.flush({ items: [], total: 0 });
      expect(c()['tripOptions']()).toEqual([]);
    });

    it('offers only the chosen vehicle’s trips', () => {
      c()['form'].controls.vehicleId.setValue('v-2');

      expect(
        c()
          ['tripOptions']()
          .map((o: { value: string }) => o.value),
      ).toEqual(['t-2']);
    });

    it('fills in the vehicle when a trip is picked, so the server accepts the pair', () => {
      c()['form'].controls.routeId.setValue('t-2');
      c()['onTripPicked']('t-2');

      expect(c()['form'].controls.vehicleId.value).toBe('v-2');
    });

    it('lets go of the trip when another vehicle is chosen', () => {
      c()['form'].controls.routeId.setValue('t-1');

      c()['form'].controls.vehicleId.setValue('v-2');

      expect(c()['form'].controls.routeId.value).toBeNull();
    });
  });
});
