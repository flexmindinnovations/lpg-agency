import { ComponentFixture, TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { MessageService } from 'primeng/api';
import { FeatureInventory } from './feature-inventory';
import {
  ApiConfiguration,
  NotifyService,
  globalErrorToastInterceptor,
  problemDetailsInterceptor,
} from '@lpg/shared/data-access';
import { PERMISSION_CHECKER } from '@lpg/shared/util';

const TRANSITIONS = {
  status_change: { filled: ['damaged', 'leakage'], empty: ['damaged'], scrap: [] },
  adjustment: { filled: ['damaged', 'leakage'], leakage: ['filled'], scrap: [] },
};

describe('FeatureInventory', () => {
  let component: FeatureInventory;
  let fixture: ComponentFixture<FeatureInventory>;
  let httpMock: HttpTestingController;
  const notify = { success: jest.fn(), error: jest.fn() };
  const permissions = signal<{ permissions: Set<string> } | null>(null);

  // Protected members read through a typed view, as other specs here do.
  const c = () => component as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

  beforeEach(async () => {
    notify.success.mockReset();
    notify.error.mockReset();
    await TestBed.configureTestingModule({
      imports: [FeatureInventory],
      providers: [
        provideHttpClient(
          withInterceptors([globalErrorToastInterceptor, problemDetailsInterceptor]),
        ),
        provideHttpClientTesting(),
        provideRouter([]),
        MessageService,
        { provide: NotifyService, useValue: notify },
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: PERMISSION_CHECKER, useFactory: () => permissions },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(FeatureInventory);
    component = fixture.componentInstance;
    httpMock = TestBed.inject(HttpTestingController);
    component.ngOnInit();
    httpMock.expectOne('http://test/api/v1/inventory/status-transitions').flush(TRANSITIONS);
    httpMock
      .match(() => true)
      .forEach((r) =>
        r.flush(
          r.request.url.endsWith('/api/v1/vendors')
            ? { items: [], total: 0, skip: 0, limit: 200 }
            : [],
        ),
      );
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('offers only the moves the domain allows (DA-17)', () => {
    expect(
      c()
        ['toStatusOptions']('status_change', 'filled')
        .map((o: { value: string }) => o.value),
    ).toEqual(['damaged', 'leakage']);
    expect(
      c()
        ['fromStatusOptions']('status_change')
        .map((o: { value: string }) => o.value),
    ).toEqual(['filled', 'empty']);
    // Adjustments may undo a status move.
    expect(c()['toStatusOptions']('adjustment', 'leakage')).toEqual([
      { label: 'Filled', value: 'filled' },
    ]);
  });

  it('moves "To" onto an allowed target when "From" changes', () => {
    c()['openStatusChangeModal']();
    const form = c()['statusChangeForm'];
    expect(form.controls.to_status.value).toBe('damaged');

    form.controls.from_status.setValue('empty');
    expect(form.controls.to_status.value).toBe('damaged');
    form.controls.to_status.setValue('damaged');
    form.controls.from_status.setValue('scrap');
    expect(form.controls.to_status.value).toBe('');
  });

  it('sends the vendor and document numbers with a GRN (DA-02, DA-34)', () => {
    c()['locationRefId'].set('w1');
    c()['openGrnModal']();
    c()['grnForm'].setValue({
      cylinder_type_id: 'ct1',
      quantity_received: 10,
      vendor_id: 'v1',
      challan_number: ' ch-1 ',
      invoice_number: '',
      truck_number: 'TS09AB1234',
    });
    c()['onSubmitGrn']();

    const req = httpMock.expectOne('http://test/api/v1/warehouses/w1/goods-receipt-notes');
    expect(req.request.body).toEqual({
      cylinder_type_id: 'ct1',
      quantity_received: 10,
      vendor_id: 'v1',
      challan_number: 'ch-1',
      invoice_number: null,
      truck_number: 'TS09AB1234',
    });
  });

  it('will not book a goods receipt without a vendor', () => {
    c()['openGrnModal']();
    c()['grnForm'].patchValue({ cylinder_type_id: 'ct1', quantity_received: 10 });

    expect(c()['grnForm'].invalid).toBe(true);
    expect(c()['grnForm'].controls.vendor_id.hasError('required')).toBe(true);

    c()['grnForm'].patchValue({ vendor_id: 'v1' });
    expect(c()['grnForm'].valid).toBe(true);
  });

  it('points only an admin at the Vendors page when there are no vendors', () => {
    expect(c()['vendors']()).toEqual([]);

    permissions.set({ permissions: new Set(['tenant:configure']) });
    expect(c()['canAddVendors']()).toBe(true);
    permissions.set({ permissions: new Set(['inventory:load']) });
    expect(c()['canAddVendors']()).toBe(false);
    permissions.set(null);
  });

  it('shows a failed drawer request inside the drawer only, and clears it on reopen (DA-16)', () => {
    c()['locationRefId'].set('w1');
    c()['openAdjustModal']();
    c()['adjustForm'].patchValue({ cylinder_type_id: 'ct1', reason: 'broken valve' });
    c()['onSubmitAdjust']();

    httpMock
      .expectOne((r) => r.url.endsWith('/adjustments'))
      .flush(
        { error_code: 'INSUFFICIENT_STOCK', title: 'Insufficient stock', detail: 'x', status: 409 },
        { status: 409, statusText: 'Conflict' },
      );

    expect(c()['drawerError']()).toBe('Not enough stock available for that quantity.');
    expect(c()['errorMessage']()).toBeNull();
    expect(notify.error).not.toHaveBeenCalled();

    c()['openAdjustModal']();
    expect(c()['drawerError']()).toBeNull();
  });

  describe('correcting a stock figure', () => {
    const filled = { cylinder_type_id: 'ct1', status: 'filled', quantity: 10 };
    const emptied = { cylinder_type_id: 'ct2', status: 'empty', quantity: 0 };

    beforeEach(() => {
      permissions.set(null);
      c()['balance'].set({ balances: [filled, emptied] });
    });

    const actions = () =>
      c()
        ['balanceColumns']()
        .find((column: { header: string }) => column.header === 'Actions');

    it('leaves lines counted down to zero out of the balance table', () => {
      expect(c()['balanceRows']()).toEqual([filled]);
    });

    it('offers no action without the permission to record a count', () => {
      expect(actions()).toBeUndefined();
    });

    it('opens the count form filled in from the row', () => {
      permissions.set({ permissions: new Set(['inventory:load']) });

      const [correct] = actions().cellRendererParams.actions;
      expect(correct.text).toBe('Correct count');
      expect(correct.visible(filled)).toBe(true);
      expect(correct.visible({ ...filled, status: 'reserved' })).toBe(false);
      correct.onAction(filled);

      expect(c()['showReconcileModal']()).toBe(true);
      expect(c()['reconcileForm'].getRawValue()).toEqual({
        cylinder_type_id: 'ct1',
        status: 'filled',
        actual_quantity: 10,
      });
      expect(c()['recordedQuantityHint']()).toContain('On record now: 10.');
    });

    it('starts empty from the toolbar button', () => {
      c()['openReconcileModal']();

      expect(c()['reconcileForm'].getRawValue()).toEqual({
        cylinder_type_id: '',
        status: 'filled',
        actual_quantity: 0,
      });
      expect(c()['recordedQuantityHint']()).toBe('');
    });
  });

  it('explains a refused self-approval next to the pending count (DA-04)', () => {
    c()['onApproveCount']({ id: 'r1' });
    httpMock
      .expectOne('http://test/api/v1/reconciliation-records/r1/approve')
      .flush(
        { error_code: 'SELF_APPROVAL_NOT_ALLOWED', title: 'x', detail: 'x', status: 409 },
        { status: 409, statusText: 'Conflict' },
      );

    expect(c()['countsError']()).toBe(
      'You recorded this count, so someone else has to approve it.',
    );
    expect(notify.error).not.toHaveBeenCalled();
  });
});
