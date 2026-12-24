import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ApiConfiguration } from './generated/api-configuration';
import type { VendorRequest } from './generated/models/vendor-request';
import { VendorService } from './vendor.service';

describe('VendorService', () => {
  let service: VendorService;
  let http: HttpTestingController;

  const vendor = { id: 'v-1', name: 'IOCL Taloja', omc: 'iocl', is_active: true };
  const body: VendorRequest = { name: 'IOCL Taloja', omc: 'iocl', phone: '9876543210' };

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'https://api.test' } },
      ],
    });
    service = TestBed.inject(VendorService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('reads every vendor in one page and returns the items', () => {
    let received: unknown;
    service.listVendors().subscribe((items) => (received = items));

    const req = http.expectOne('https://api.test/api/v1/vendors?limit=200');
    expect(req.request.method).toBe('GET');
    req.flush({ items: [vendor], total: 1, skip: 0, limit: 200 });

    expect(received).toEqual([vendor]);
  });

  it('asks only for active vendors when a receipt is being booked', () => {
    service.listVendors({ activeOnly: true }).subscribe();

    const req = http.expectOne('https://api.test/api/v1/vendors?limit=200&is_active=true');
    req.flush({ items: [], total: 0, skip: 0, limit: 200 });
  });

  it('reads one vendor by its id, for the edit page', () => {
    let received: unknown;
    service.getVendor('v-1').subscribe((v) => (received = v));

    const req = http.expectOne('https://api.test/api/v1/vendors/v-1');
    expect(req.request.method).toBe('GET');
    req.flush(vendor);

    expect(received).toEqual(vendor);
  });

  it('creates, updates and deactivates a vendor', () => {
    const results: unknown[] = [];
    service.createVendor(body).subscribe((v) => results.push(v));
    const created = http.expectOne('https://api.test/api/v1/vendors');
    expect(created.request.method).toBe('POST');
    expect(created.request.body).toEqual(body);
    created.flush(vendor);

    service.updateVendor('v-1', body).subscribe((v) => results.push(v));
    const updated = http.expectOne('https://api.test/api/v1/vendors/v-1');
    expect(updated.request.method).toBe('PUT');
    expect(updated.request.body).toEqual(body);
    updated.flush(vendor);

    service.setActive('v-1', false).subscribe((v) => results.push(v));
    const toggled = http.expectOne('https://api.test/api/v1/vendors/v-1/active');
    expect(toggled.request.method).toBe('POST');
    expect(toggled.request.body).toEqual({ is_active: false });
    toggled.flush({ ...vendor, is_active: false });

    expect(results).toHaveLength(3);
  });
});
