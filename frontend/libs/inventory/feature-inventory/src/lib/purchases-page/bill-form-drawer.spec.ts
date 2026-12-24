import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { provideRouter } from '@angular/router';
import { MessageService } from 'primeng/api';
import {
  ApiConfiguration,
  NotifyService,
  type CylinderTypeResponse,
  type VendorBillResponse,
  type VendorResponse,
} from '@lpg/shared/data-access';
import { BillFormDrawer } from './bill-form-drawer';

const API = 'http://test/api/v1';
const VENDORS = [{ id: 'v-1', name: 'Supergas Pune Plant', is_active: true }] as VendorResponse[];
const TYPES = [
  { id: 'c-1', name: '21 kg Commercial', gst_rate_percent: '18.00', is_active: true },
] as CylinderTypeResponse[];

describe('BillFormDrawer', () => {
  let fixture: ComponentFixture<BillFormDrawer>;
  let http: HttpTestingController;
  const notify = { success: jest.fn(), warn: jest.fn() };
  const saved = jest.fn();
  const c = () => fixture.componentInstance as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

  async function create(vendors = VENDORS, types = TYPES): Promise<void> {
    notify.success.mockReset();
    saved.mockReset();
    await TestBed.configureTestingModule({
      imports: [BillFormDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideNoopAnimations(),
        provideRouter([]),
        MessageService,
        { provide: NotifyService, useValue: notify },
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(BillFormDrawer);
    http = TestBed.inject(HttpTestingController);
    fixture.componentRef.setInput('vendors', vendors);
    fixture.componentRef.setInput('cylinderTypes', types);
    fixture.componentInstance.saved.subscribe(saved);
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
  }

  function fillSampleBill(): void {
    c()['form'].patchValue({
      vendorId: 'v-1',
      billNumber: ' SG-1 ',
      billDate: new Date(2026, 11, 1),
      terms: 'CASH',
    });
    c()['lines'].at(0).patchValue({ cylinderTypeId: 'c-1', quantity: 55, rate: '2389.2545' });
  }

  afterEach(() => http.verify());

  it('shows the lines and totals as the server will work them', () => {
    return create().then(() => {
      fillSampleBill();

      expect(c()['totals']().subTotalPaise).toBe(13140900);
      expect(c()['totals']().taxTotalPaise).toBe(2365362);
      expect(c()['totals']().totalPaise).toBe(15506262);
      expect(c()['gstLabel']('c-1')).toBe('18%');
    });
  });

  it('suggests the round-off that makes a whole rupee, and counts it in the total', async () => {
    await create();
    fillSampleBill();
    c()['roundToRupee']();

    expect(c()['form'].controls.roundOff.value).toBe('0.38');
    expect(c()['totals']().totalPaise).toBe(15506300);
  });

  it('adds and removes lines but keeps at least one', async () => {
    await create();
    c()['addLine']();
    expect(c()['lines'].length).toBe(2);
    c()['removeLine'](0);
    expect(c()['lines'].length).toBe(1);
  });

  it('will not save an unfinished bill', async () => {
    await create();
    c()['submit']();

    expect(c()['form'].invalid).toBe(true);
    http.expectNone(`${API}/vendor-bills`);
  });

  it('refuses a rate with too many decimals and a round-off beyond a rupee', async () => {
    await create();
    fillSampleBill();
    c()['lines'].at(0).patchValue({ rate: '1.23456' });
    c()['form'].patchValue({ roundOff: '1.50' });

    expect(c()['lines'].at(0).controls.rate.invalid).toBe(true);
    expect(c()['form'].controls.roundOff.invalid).toBe(true);
  });

  it('records the bill and reports it back', async () => {
    await create();
    fillSampleBill();
    c()['submit']();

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
    const bill = { id: 'b-1', bill_number: 'SG-1' } as VendorBillResponse;
    req.flush(bill);

    expect(saved).toHaveBeenCalledWith(bill);
    expect(notify.success).toHaveBeenCalledWith('Bill SG-1 recorded.');
    expect(c()['visible']()).toBe(false);
  });

  it('opens a bill for rewriting filled in, and saves it with a PUT', async () => {
    await create();
    const existing = {
      id: 'b-1',
      vendor_id: 'v-1',
      bill_number: 'SG-9',
      bill_date: '2026-11-30',
      due_date: '2026-12-15',
      terms: 'NET15',
      notes: 'n',
      round_off: '-0.20',
      lines: [{ cylinder_type_id: 'c-1', quantity: 3, rate: '100.0000' }],
    } as VendorBillResponse;
    fixture.componentRef.setInput('bill', existing);
    fixture.componentRef.setInput('visible', false);
    fixture.detectChanges();
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();

    expect(c()['form'].getRawValue()).toMatchObject({
      vendorId: 'v-1',
      billNumber: 'SG-9',
      terms: 'NET15',
      roundOff: '-0.20',
    });
    expect(c()['lines'].at(0).getRawValue()).toEqual({
      cylinderTypeId: 'c-1',
      quantity: 3,
      rate: '100.0000',
    });

    c()['submit']();
    const req = http.expectOne(`${API}/vendor-bills/b-1`);
    expect(req.request.method).toBe('PUT');
    req.flush({ ...existing, bill_number: 'SG-9' });
    expect(notify.success).toHaveBeenCalledWith('Bill SG-9 updated.');
  });

  it('tells an admin what is missing instead of showing a form that cannot work', async () => {
    await create([], TYPES);
    expect(fixture.nativeElement.ownerDocument.body.textContent).toContain('no active vendors');
  });

  it('points at Cylinders & Prices when the agency has no cylinder sizes', async () => {
    await create(VENDORS, []);
    const text = fixture.nativeElement.ownerDocument.body.textContent as string;
    expect(text).toContain('no cylinder sizes');
    expect(text).toContain('Cylinders & Prices');
  });
});
