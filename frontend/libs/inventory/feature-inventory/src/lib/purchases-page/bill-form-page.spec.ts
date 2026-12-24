import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { ActivatedRoute, Router, provideRouter } from '@angular/router';
import { MessageService } from 'primeng/api';
import { ApiConfiguration, NotifyService, type VendorBillResponse } from '@lpg/shared/data-access';
import { BillFormPage } from './bill-form-page';

const API = 'http://test/api/v1';
const VENDORS = [
  { id: 'v-1', name: 'Supergas Pune Plant', is_active: true },
  { id: 'v-2', name: 'Closed Depot', is_active: false },
];
const TYPES = [
  { id: 'c-1', name: '21 kg Commercial', gst_rate_percent: '18.00', is_active: true },
  { id: 'c-2', name: 'Retired', gst_rate_percent: '18.00', is_active: false },
];

const EXISTING = {
  id: 'b-1',
  vendor_id: 'v-2',
  bill_number: 'SG-9',
  bill_date: '2026-11-30',
  due_date: '2026-12-15',
  terms: 'NET15',
  notes: 'n',
  round_off: '-0.20',
  is_cancelled: false,
  lines: [{ cylinder_type_id: 'c-1', quantity: 3, rate: '100.0000', received_quantity: 0 }],
  payments: [],
} as unknown as VendorBillResponse;

describe('BillFormPage', () => {
  let fixture: ComponentFixture<BillFormPage>;
  let http: HttpTestingController;
  let navigate: jest.SpyInstance;
  const notify = { success: jest.fn(), warn: jest.fn() };
  const page = () => fixture.componentInstance as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  const el = () => fixture.nativeElement as HTMLElement;
  const text = () => el().textContent ?? '';
  const click = (label: string) => {
    [...el().querySelectorAll<HTMLButtonElement>('button')]
      .find((b) => b.textContent?.includes(label))
      ?.click();
    fixture.detectChanges();
  };

  async function create(
    options: {
      id?: string | null;
      bill?: VendorBillResponse | null;
      vendors?: unknown[];
      types?: unknown[];
    } = {},
  ): Promise<void> {
    const { id = null, bill = null, vendors = VENDORS, types = TYPES } = options;
    notify.success.mockReset();
    await TestBed.configureTestingModule({
      imports: [BillFormPage],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideNoopAnimations(),
        provideRouter([]),
        MessageService,
        { provide: NotifyService, useValue: notify },
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: { get: () => id } } } },
      ],
    }).compileComponents();
    navigate = jest.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(BillFormPage);
    fixture.detectChanges();
    http.expectOne((r) => r.url === `${API}/vendors`).flush({ items: vendors, total: 2 });
    http.expectOne(`${API}/admin/cylinder-types`).flush(types);
    if (id) http.expectOne(`${API}/vendor-bills/${id}`).flush(bill);
    fixture.detectChanges();
  }

  function fillSampleBill(): void {
    page()['form'].controls.details.patchValue({
      vendorId: 'v-1',
      billNumber: ' SG-1 ',
      billDate: new Date(2026, 11, 1),
      terms: 'CASH',
    });
    page()['lines'].at(0).patchValue({ cylinderTypeId: 'c-1', quantity: 55, rate: '2389.2545' });
    fixture.detectChanges();
  }

  afterEach(() => {
    http.verify();
    jest.restoreAllMocks();
  });

  describe('recording a bill', () => {
    beforeEach(() => create());

    it('starts on Bill details with only active vendors and cylinder sizes on offer', () => {
      expect(page()['title']()).toBe('Record a vendor bill');
      expect(text()).toContain('Step 1 of 3');
      expect(el().querySelector('#bill-number')).not.toBeNull();
      expect(
        page()
          ['vendorOptions']()
          .map((v: { id: string }) => v.id),
      ).toEqual(['v-1']);
      expect(
        page()
          ['cylinderTypes']()
          .map((t: { id: string }) => t.id),
      ).toEqual(['c-1']);
    });

    it('will not leave the first step without a vendor, a number and a date', () => {
      click('Next');

      expect(page()['step']()).toBe(1);
      expect(text()).toContain('Choose the vendor who sent the bill.');
      expect(text()).toContain('Enter the number printed on the bill.');
      expect(text()).toContain('Choose the date on the bill.');
    });

    it('shows the lines and totals as the server will work them', () => {
      fillSampleBill();

      expect(page()['totals']().subTotalPaise).toBe(13140900);
      expect(page()['totals']().taxTotalPaise).toBe(2365362);
      expect(page()['totals']().totalPaise).toBe(15506262);
      expect(page()['gstLabel']('c-1')).toBe('18%');
    });

    it('will not leave the cylinder step with an unfinished line', () => {
      fillSampleBill();
      click('Next');
      expect(page()['step']()).toBe(2);
      page()['lines'].at(0).patchValue({ quantity: null });
      click('Next');

      expect(page()['step']()).toBe(2);
      expect(text()).toContain('Enter how many.');
    });

    it('adds and removes lines but keeps at least one', () => {
      page()['addLine']();
      expect(page()['lines'].length).toBe(2);
      page()['removeLine'](0);
      expect(page()['lines'].length).toBe(1);
    });

    it('refuses a rate with too many decimals and a round-off beyond a rupee', () => {
      fillSampleBill();
      page()['lines'].at(0).patchValue({ rate: '1.23456' });
      page()['form'].controls.totals.patchValue({ roundOff: '1.50' });

      expect(page()['lines'].at(0).controls.rate.invalid).toBe(true);
      expect(page()['form'].controls.totals.controls.roundOff.invalid).toBe(true);
    });

    it('reviews the bill and suggests the round-off that makes a whole rupee', () => {
      fillSampleBill();
      click('Next');
      click('Next');

      expect(page()['step']()).toBe(3);
      expect(text()).toContain('Supergas Pune Plant');
      expect(text()).toContain('SG-1');
      expect(text()).toContain('21 kg Commercial');

      page()['roundToRupee']();
      fixture.detectChanges();
      expect(page()['form'].controls.totals.controls.roundOff.value).toBe('0.38');
      expect(page()['totals']().totalPaise).toBe(15506300);
    });

    it('goes back to a step from its Edit link on Review', () => {
      fillSampleBill();
      click('Next');
      click('Next');

      [...el().querySelectorAll<HTMLButtonElement>('button')]
        .filter((b) => b.textContent?.includes('Edit'))[1]
        .click();
      fixture.detectChanges();

      expect(page()['step']()).toBe(2);
    });

    it('will not save an unfinished bill, and sends the user to the step that needs work', () => {
      page()['step'].set(3);
      fixture.detectChanges();
      page()['save']();
      fixture.detectChanges();

      http.expectNone(`${API}/vendor-bills`);
      expect(page()['step']()).toBe(1);
    });

    it('records the bill, then goes to the list with that bill open', () => {
      fillSampleBill();
      page()['save']();

      const req = http.expectOne(`${API}/vendor-bills`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({
        vendor_id: 'v-1',
        bill_number: 'SG-1',
        bill_date: '2026-12-01',
        due_date: null,
        terms: 'CASH',
        notes: null,
        round_off: '0.00',
        lines: [{ cylinder_type_id: 'c-1', quantity: 55, rate: '2389.2545' }],
      });
      req.flush({ id: 'b-1', bill_number: 'SG-1' });

      expect(notify.success).toHaveBeenCalledWith('Bill SG-1 recorded.');
      expect(navigate).toHaveBeenCalledWith(['/purchases'], { queryParams: { bill: 'b-1' } });
      expect(page()['hasUnsavedChanges']()).toBe(false);
    });

    it('does not save twice while a save is under way', () => {
      fillSampleBill();
      page()['save']();
      page()['save']();

      http.expectOne(`${API}/vendor-bills`).flush({ id: 'b-1', bill_number: 'SG-1' });
    });

    it('knows about typed-in changes, so leaving can ask first', () => {
      expect(page()['hasUnsavedChanges']()).toBe(false);
      page()['form'].controls.details.controls.billNumber.markAsDirty();
      expect(page()['hasUnsavedChanges']()).toBe(true);
    });

    it('Cancel returns to the list', () => {
      click('Cancel');
      expect(navigate).toHaveBeenCalledWith(['/purchases']);
    });
  });

  describe('rewriting a bill', () => {
    beforeEach(() => create({ id: 'b-1', bill: EXISTING }));

    it('loads the bill by the id in the address and fills every step', () => {
      expect(page()['title']()).toBe('Edit vendor bill');
      expect(page()['form'].getRawValue()).toMatchObject({
        details: { vendorId: 'v-2', billNumber: 'SG-9', terms: 'NET15', notes: 'n' },
        totals: { roundOff: '-0.20' },
      });
      expect(page()['lines'].at(0).getRawValue()).toEqual({
        cylinderTypeId: 'c-1',
        quantity: 3,
        rate: '100.0000',
      });
      expect(page()['hasUnsavedChanges']()).toBe(false);
    });

    it("still offers the bill's own vendor after it has been deactivated", () => {
      expect(
        page()
          ['vendorOptions']()
          .map((v: { id: string }) => v.id),
      ).toEqual(['v-1', 'v-2']);
    });

    it('saves a change with a PUT to that bill', () => {
      page()['form'].controls.details.patchValue({ terms: 'CASH' });
      page()['save']();

      const req = http.expectOne(`${API}/vendor-bills/b-1`);
      expect(req.request.method).toBe('PUT');
      expect(req.request.body.terms).toBe('CASH');
      req.flush(EXISTING);

      expect(notify.success).toHaveBeenCalledWith('Bill SG-9 updated.');
      expect(navigate).toHaveBeenCalledWith(['/purchases'], { queryParams: { bill: 'b-1' } });
    });
  });

  it('will not open a bill that already has stock received against it', async () => {
    const received = {
      ...EXISTING,
      lines: [{ ...EXISTING.lines[0], received_quantity: 1 }],
    } as VendorBillResponse;
    await create({ id: 'b-1', bill: received });

    expect(text()).toContain('This bill cannot be opened for changes');
    expect(text()).toContain('Stock has been received');
    expect(el().querySelector('lpg-step-form')).toBeNull();
    click('Back to purchases');
    expect(navigate).toHaveBeenCalledWith(['/purchases']);
  });

  it('will not open a cancelled bill', async () => {
    await create({ id: 'b-1', bill: { ...EXISTING, is_cancelled: true } as VendorBillResponse });

    expect(text()).toContain('This bill is cancelled.');
  });

  it('tells an admin what is missing instead of showing a form that cannot work', async () => {
    await create({ vendors: [] });
    expect(text()).toContain('no active vendors');
    expect(el().querySelector('lpg-step-form')).toBeNull();
  });

  it('points at Cylinders & Prices when the agency has no cylinder sizes', async () => {
    await create({ types: [] });
    expect(text()).toContain('no cylinder sizes');
    expect(text()).toContain('Cylinders & Prices');
  });
});
