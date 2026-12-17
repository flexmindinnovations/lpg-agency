import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import {
  ApiConfiguration,
  problemDetailsInterceptor,
  type CustomerResponse,
} from '@lpg/shared/data-access';
import { PERMISSION_CHECKER } from '@lpg/shared/util';
import { MasterRouteDetailDrawer } from './master-route-detail-drawer';

const API = 'http://test/api/v1/route-management/master-routes';

const DETAIL = {
  master_route: {
    id: 'm1',
    branch_id: 'b1',
    name: 'Pune - Lonavala',
    start: { latitude: 18.5, longitude: 73.8, label: 'Pune godown' },
    end: { latitude: 18.7, longitude: 73.4, label: 'Lonavala' },
    corridor_km: 3,
    covered_pincodes: [],
    is_active: true,
    member_count: 1,
    trips_on_day: 0,
  },
  members: [
    {
      address_id: 'a1',
      customer_id: 'c1',
      customer_name: 'Asha Gas Stores',
      phone_number: '9000000000',
      line_1: '12 Market Road',
      area: 'Talegaon',
      city: 'Pune',
      pincode: '410507',
    },
  ],
};

const CUSTOMER = {
  id: 'c2',
  full_name: 'Meena Traders',
  addresses: [
    { id: 'a1', line_1: '12 Market Road', pincode: '410507' },
    { id: 'a2', line_1: '3 Station Road', area: 'Vadgaon', pincode: '410406' },
    { id: 'a3', line_1: '9 Lake View', pincode: '410406' },
  ],
} as unknown as CustomerResponse;

interface Form {
  members: () => { address_id: string }[];
  customer: () => CustomerResponse | null;
  picks: () => { id: string; checked: boolean }[];
  pickedIds: () => string[];
  error: () => string | null;
  onCustomerPicked: (customer: CustomerResponse | null) => void;
  togglePick: (id: string, checked: boolean) => void;
  addCustomer: () => void;
  findOnMap: (which: 'start' | 'end') => void;
  locating: () => 'start' | 'end' | null;
}

const PLACES = 'http://test/api/v1/route-management/places';

/** The same route with its Start typed as a landmark, not yet on the map. */
const UNLOCATED = {
  ...DETAIL,
  master_route: { ...DETAIL.master_route, start: { label: 'Kondhwa, Pune' } },
};

describe('MasterRouteDetailDrawer', () => {
  function open(detail: unknown = DETAIL) {
    TestBed.configureTestingModule({
      imports: [MasterRouteDetailDrawer],
      providers: [
        provideHttpClient(withInterceptors([problemDetailsInterceptor])),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        {
          provide: PERMISSION_CHECKER,
          useValue: signal({ permissions: new Set(['routes:manage']) }),
        },
      ],
    });
    const fixture = TestBed.createComponent(MasterRouteDetailDrawer);
    fixture.componentRef.setInput('masterRouteId', 'm1');
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne((req) => req.url === `${API}/m1`).flush(detail);
    fixture.detectChanges();
    return { fixture, form: fixture.componentInstance as unknown as Form, http };
  }

  it('loads the master route and the customers on it', () => {
    const { form } = open();

    expect(form.members().map((m) => m.address_id)).toEqual(['a1']);
  });

  it('offers only the addresses of a chosen customer that are not already on the route', () => {
    const { form } = open();

    form.onCustomerPicked(CUSTOMER);

    expect(form.picks().map((p) => p.id)).toEqual(['a2', 'a3']);
    expect(form.pickedIds()).toEqual(['a2', 'a3']);
  });

  it('adds only the ticked addresses, then shows the route again', () => {
    const { fixture, form, http } = open();
    const changed = jest.fn();
    fixture.componentInstance.membersChanged.subscribe(changed);
    form.onCustomerPicked(CUSTOMER);
    form.togglePick('a3', false);

    form.addCustomer();

    const add = http.expectOne(`${API}/m1/members`);
    expect(add.request.method).toBe('POST');
    expect(add.request.body).toEqual({ customer_id: 'c2', address_ids: ['a2'] });
    add.flush([]);
    http.expectOne((req) => req.url === `${API}/m1`).flush(DETAIL);
    expect(changed).toHaveBeenCalledTimes(1);
    expect(form.customer()).toBeNull();
  });

  it('adds nothing when every address is unticked', () => {
    const { form, http } = open();
    form.onCustomerPicked(CUSTOMER);
    form.togglePick('a2', false);
    form.togglePick('a3', false);

    form.addCustomer();

    http.expectNone(`${API}/m1/members`);
  });

  describe('a Start or End that is not on the map yet', () => {
    it('is looked up by its name and saved with the position found, keeping its name', () => {
      const { fixture, form, http } = open(UNLOCATED);
      const changed = jest.fn();
      fixture.componentInstance.membersChanged.subscribe(changed);

      form.findOnMap('start');

      expect(form.locating()).toBe('start');
      const search = http.expectOne((req) => req.url === PLACES);
      expect(search.request.params.get('q')).toBe('Kondhwa, Pune');
      search.flush({
        items: [{ label: 'Kondhwa, Pune, Maharashtra', latitude: 18.46, longitude: 73.89 }],
      });
      const save = http.expectOne(`${API}/m1`);
      expect(save.request.method).toBe('PUT');
      expect(save.request.body.start).toEqual({
        latitude: 18.46,
        longitude: 73.89,
        label: 'Kondhwa, Pune',
      });
      expect(save.request.body.end).toEqual(DETAIL.master_route.end);
      save.flush(DETAIL.master_route);
      http.expectOne((req) => req.url === `${API}/m1`).flush(DETAIL);
      expect(changed).toHaveBeenCalledTimes(1);
      expect(form.locating()).toBeNull();
    });

    it('says so, and saves nothing, when the map finds no such place', () => {
      const { form, http } = open(UNLOCATED);

      form.findOnMap('start');
      http.expectOne((req) => req.url === PLACES).flush({ items: [] });

      expect(form.error()).toContain('Kondhwa, Pune');
      expect(form.locating()).toBeNull();
    });

    it('says so when place search cannot be used today', () => {
      const { form, http } = open(UNLOCATED);

      form.findOnMap('start');
      http
        .expectOne((req) => req.url === PLACES)
        .flush(
          {
            error_code: 'PLACE_SEARCH_LIMIT_REACHED',
            title: 'Limit',
            detail: 'No more searches today.',
            status: 429,
          },
          { status: 429, statusText: 'Too many' },
        );

      expect(form.error()).toBeTruthy();
      expect(form.locating()).toBeNull();
    });
  });

  it('names the route, not its id, when the server cannot find it', () => {
    const { form, http } = open();
    form.onCustomerPicked(CUSTOMER);

    form.addCustomer();
    http.expectOne(`${API}/m1/members`).flush(
      {
        error_code: 'RESOURCE_NOT_FOUND',
        title: 'Not found',
        detail: 'No master route visible with id 9cfffeab-f5e2-49f8-9c59-7798ca595a69.',
        status: 404,
      },
      { status: 404, statusText: 'Not Found' },
    );

    expect(form.error()).toContain('"Pune - Lonavala" could not be found');
    expect(form.error()).not.toMatch(/[0-9a-f]{8}-[0-9a-f]{4}/);
  });

  it('says why an address cannot be added', () => {
    const { form, http } = open();
    form.onCustomerPicked(CUSTOMER);

    form.addCustomer();
    http.expectOne(`${API}/m1/members`).flush(
      {
        error_code: 'CONFLICT',
        title: 'Conflict',
        detail:
          'An address can ride only one master route. Meena Traders: already on Pune - Satara',
        status: 409,
      },
      { status: 409, statusText: 'Conflict' },
    );

    expect(form.error()).toBeTruthy();
  });
});
