import { ComponentFixture, TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ConfirmationService, MessageService } from 'primeng/api';
import { ApiConfiguration, NotifyService, type VendorResponse } from '@lpg/shared/data-access';
import { PERMISSION_CHECKER } from '@lpg/shared/util';
import { VendorsPage } from './vendors-page';

const VENDOR = {
  id: 'v-1',
  name: 'IOCL Taloja',
  omc: 'iocl',
  phone: '+919876543210',
  state_name: 'Maharashtra',
  bank_account_number: '123456789012',
  bank_account_masked: '••••9012',
  is_active: true,
} as VendorResponse;

describe('VendorsPage', () => {
  let component: VendorsPage;
  let fixture: ComponentFixture<VendorsPage>;
  let http: HttpTestingController;
  const notify = { success: jest.fn(), error: jest.fn() };
  const permissions = signal<{ permissions: Set<string> } | null>(null);
  const confirm = jest.fn();

  const c = () => component as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  const flushList = (items: VendorResponse[]) =>
    http
      .expectOne((r) => r.url.endsWith('/api/v1/vendors'))
      .flush({ items, total: items.length, skip: 0, limit: 200 });

  async function create(granted: string[], vendors: VendorResponse[] = [VENDOR]): Promise<void> {
    permissions.set({ permissions: new Set(granted) });
    notify.success.mockReset();
    confirm.mockReset();
    await TestBed.configureTestingModule({
      imports: [VendorsPage],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([]),
        MessageService,
        { provide: ConfirmationService, useValue: { confirm } },
        { provide: NotifyService, useValue: notify },
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: PERMISSION_CHECKER, useFactory: () => permissions },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(VendorsPage);
    component = fixture.componentInstance;
    http = TestBed.inject(HttpTestingController);
    component.ngOnInit();
    flushList(vendors);
  }

  afterEach(() => http.verify());

  describe('for an admin', () => {
    beforeEach(() => create(['inventory:read', 'tenant:configure']));

    it('lists the vendors and offers the row action', () => {
      expect(c()['vendors']()).toEqual([VENDOR]);
      expect(c()['canManage']()).toBe(true);
      expect(
        c()
          ['columns']()
          .some((col: { field?: string }) => col.field === 'actions'),
      ).toBe(true);
    });

    it('opens a vendor in the edit form, filled from the saved record', () => {
      c()['open'](VENDOR);

      expect(c()['mode']()).toBe('edit');
      expect(c()['drawerVisible']()).toBe(true);
      expect(c()['form'].getRawValue()).toMatchObject({
        name: 'IOCL Taloja',
        omc: 'iocl',
        state: 'Maharashtra',
        bankAccountNumber: '123456789012',
      });
    });

    it('will not save without a name, an OMC and a phone number', () => {
      c()['openAdd']();
      c()['submit']();

      expect(c()['form'].invalid).toBe(true);
      http.expectNone('http://test/api/v1/vendors');
    });

    it('refuses a malformed GSTIN, PAN and IFSC before calling the server', () => {
      c()['openAdd']();
      c()['form'].patchValue({
        name: 'X',
        omc: 'iocl',
        phone: '9876543210',
        gstin: 'BAD',
        pan: 'BAD',
        bankIfsc: 'BAD',
      });

      expect(c()['form'].controls.gstin.hasError('identifier')).toBe(true);
      expect(c()['form'].controls.pan.hasError('identifier')).toBe(true);
      expect(c()['form'].controls.bankIfsc.hasError('identifier')).toBe(true);
    });

    it('adds a vendor, closes the drawer and reloads the list', () => {
      c()['openAdd']();
      c()['form'].patchValue({ name: ' BPCL Uran ', omc: 'bpcl', phone: '98765 43210' });
      c()['submit']();

      const req = http.expectOne('http://test/api/v1/vendors');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toMatchObject({
        name: 'BPCL Uran',
        omc: 'bpcl',
        phone: '98765 43210',
        gstin: null,
      });
      req.flush({ ...VENDOR, name: 'BPCL Uran' });

      expect(notify.success).toHaveBeenCalledWith('Vendor "BPCL Uran" added.');
      expect(c()['drawerVisible']()).toBe(false);
      flushList([VENDOR]);
    });

    it('saves an edit with a PUT to that vendor', () => {
      c()['open'](VENDOR);
      c()['form'].patchValue({ city: 'Navi Mumbai' });
      c()['submit']();

      const req = http.expectOne('http://test/api/v1/vendors/v-1');
      expect(req.request.method).toBe('PUT');
      expect(req.request.body.city).toBe('Navi Mumbai');
      req.flush(VENDOR);
      flushList([VENDOR]);
    });

    it('asks before deactivating, and activates straight away', () => {
      c()['toggleActive'](VENDOR);
      expect(confirm).toHaveBeenCalledTimes(1);
      http.expectNone('http://test/api/v1/vendors/v-1/active');

      confirm.mock.calls[0][0].accept();
      const off = http.expectOne('http://test/api/v1/vendors/v-1/active');
      expect(off.request.body).toEqual({ is_active: false });
      off.flush({ ...VENDOR, is_active: false });
      flushList([]);

      c()['toggleActive']({ ...VENDOR, is_active: false });
      const on = http.expectOne('http://test/api/v1/vendors/v-1/active');
      expect(on.request.body).toEqual({ is_active: true });
      on.flush(VENDOR);
      flushList([VENDOR]);
    });
  });

  describe('for someone who can only read', () => {
    beforeEach(() => create(['inventory:read']));

    it('shows the list read-only, with no action column', () => {
      expect(c()['canManage']()).toBe(false);
      expect(
        c()
          ['columns']()
          .some((col: { field?: string }) => col.field === 'actions'),
      ).toBe(false);
    });

    it('opens a vendor as details, never as a form', () => {
      c()['open'](VENDOR);

      expect(c()['mode']()).toBe('view');
      expect(c()['drawerHeader']()).toBe('IOCL Taloja');
    });
  });
});
