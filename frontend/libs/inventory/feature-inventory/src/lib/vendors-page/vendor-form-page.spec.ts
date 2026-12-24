import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ActivatedRoute, Router } from '@angular/router';
import { MessageService } from 'primeng/api';
import { ApiConfiguration, NotifyService, type VendorResponse } from '@lpg/shared/data-access';
import { VendorFormPage } from './vendor-form-page';

const VENDOR = {
  id: 'v-1',
  name: 'IOCL Taloja',
  omc: 'iocl',
  phone: '+919876543210',
  city: 'Navi Mumbai',
  state_name: 'Maharashtra',
  bank_account_number: '123456789012',
  is_active: true,
} as VendorResponse;

describe('VendorFormPage', () => {
  let fixture: ComponentFixture<VendorFormPage>;
  let http: HttpTestingController;
  const notify = { success: jest.fn(), error: jest.fn() };
  const navigate = jest.fn();

  const page = () => fixture.componentInstance as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  const el = () => fixture.nativeElement as HTMLElement;
  const text = () => el().textContent ?? '';
  const click = (label: string) => {
    [...el().querySelectorAll<HTMLButtonElement>('button')]
      .find((b) => b.textContent?.includes(label))
      ?.click();
    fixture.detectChanges();
  };

  async function create(id: string | null): Promise<void> {
    notify.success.mockReset();
    navigate.mockReset();
    await TestBed.configureTestingModule({
      imports: [VendorFormPage],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        MessageService,
        { provide: NotifyService, useValue: notify },
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: Router, useValue: { navigate } },
        {
          provide: ActivatedRoute,
          useValue: { snapshot: { paramMap: { get: () => id } } },
        },
      ],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(VendorFormPage);
    fixture.detectChanges();
  }

  const fillRequired = () => {
    page()['form'].controls.supplier.patchValue({ name: ' BPCL Uran ', omc: 'bpcl' });
    page()['form'].controls.contact.patchValue({ phone: '98765 43210' });
    fixture.detectChanges();
  };

  afterEach(() => http.verify());

  describe('adding a vendor', () => {
    beforeEach(() => create(null));

    it('starts on the Supplier step with the add wording', () => {
      expect(page()['title']()).toBe('Add a vendor');
      expect(text()).toContain('Supplier');
      expect(text()).toContain('Step 1 of 4');
      expect(el().querySelector('#vendor-name')).not.toBeNull();
    });

    it('stays on a step whose required fields are empty, and shows why', () => {
      click('Next');

      expect(page()['step']()).toBe(1);
      expect(page()['form'].controls.supplier.controls.name.touched).toBe(true);
      expect(text()).toContain('Vendor name is required.');
    });

    it('goes through the steps and shows everything typed on Review', () => {
      fillRequired();
      page()['form'].controls.contact.patchValue({ city: 'Raigad' });
      page()['form'].controls.tax.patchValue({ bankAccountNumber: '123456789012' });
      click('Next');
      click('Next');
      expect(page()['step']()).toBe(3);
      click('Next');

      expect(page()['step']()).toBe(4);
      expect(text()).toContain('Review');
      expect(text()).toContain('BPCL (Bharatgas)');
      expect(text()).toContain('Raigad');
      expect(text()).toContain('••••9012');
      expect(text()).not.toContain('123456789012');
      expect(text()).toContain('Add vendor');
    });

    it('goes back to a step from its Edit link on Review', () => {
      fillRequired();
      click('Next');
      click('Next');
      click('Next');
      expect(page()['step']()).toBe(4);

      [...el().querySelectorAll<HTMLButtonElement>('button')]
        .filter((b) => b.textContent?.includes('Edit'))[1]
        .click();
      fixture.detectChanges();

      expect(page()['step']()).toBe(2);
    });

    it('saves with a POST of the trimmed request, then returns to the list', () => {
      fillRequired();
      page()['save']();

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
      expect(navigate).toHaveBeenCalledWith(['/vendors']);
      expect(page()['hasUnsavedChanges']()).toBe(false);
    });

    it('sends the user back to the first step that is not valid instead of saving', () => {
      page()['form'].controls.supplier.patchValue({ name: 'X', omc: 'iocl' });
      page()['form'].controls.contact.patchValue({ phone: '98765 43210' });
      page()['form'].controls.tax.patchValue({ gstin: 'BAD' });
      page()['step'].set(4);
      fixture.detectChanges();

      page()['save']();
      fixture.detectChanges();

      http.expectNone('http://test/api/v1/vendors');
      expect(page()['step']()).toBe(3);
      expect(text()).toContain('Enter a valid 15-character GSTIN.');
    });

    it('does not save twice while a save is under way', () => {
      fillRequired();
      page()['save']();
      page()['save']();

      http.expectOne('http://test/api/v1/vendors').flush(VENDOR);
    });

    it('knows about typed-in changes, so leaving can ask first', () => {
      expect(page()['hasUnsavedChanges']()).toBe(false);
      page()['form'].controls.supplier.controls.name.markAsDirty();
      expect(page()['hasUnsavedChanges']()).toBe(true);
    });

    it('Cancel returns to the list', () => {
      click('Cancel');
      expect(navigate).toHaveBeenCalledWith(['/vendors']);
    });
  });

  describe('editing a vendor', () => {
    beforeEach(() => create('v-1'));

    it('loads the vendor by the id in the address and fills every step', () => {
      expect(page()['loading']()).toBe(true);
      http.expectOne('http://test/api/v1/vendors/v-1').flush(VENDOR);
      fixture.detectChanges();

      expect(page()['title']()).toBe('Edit vendor');
      expect(page()['form'].getRawValue()).toMatchObject({
        supplier: { name: 'IOCL Taloja', omc: 'iocl' },
        contact: { city: 'Navi Mumbai', state: 'Maharashtra' },
        tax: { bankAccountNumber: '123456789012' },
      });
      expect(page()['hasUnsavedChanges']()).toBe(false);
    });

    it('saves a change with a PUT to that vendor', () => {
      http.expectOne('http://test/api/v1/vendors/v-1').flush(VENDOR);
      page()['form'].controls.contact.patchValue({ city: 'Pune' });
      page()['save']();

      const req = http.expectOne('http://test/api/v1/vendors/v-1');
      expect(req.request.method).toBe('PUT');
      expect(req.request.body.city).toBe('Pune');
      req.flush(VENDOR);

      expect(notify.success).toHaveBeenCalledWith('Vendor "IOCL Taloja" updated.');
      expect(navigate).toHaveBeenCalledWith(['/vendors']);
    });

    it('says so, with a way back, when the vendor cannot be opened', () => {
      http
        .expectOne('http://test/api/v1/vendors/v-1')
        .flush({ detail: 'Vendor not found' }, { status: 404, statusText: 'Not Found' });
      fixture.detectChanges();

      expect(text()).toContain('This vendor could not be opened');
      click('Back to vendors');
      expect(navigate).toHaveBeenCalledWith(['/vendors']);
    });
  });
});
