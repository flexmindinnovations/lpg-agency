import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import {
  ApiConfiguration,
  problemDetailsInterceptor,
  type BranchResponse,
  type CustomerResponse,
  type MasterRouteMemberResponse,
  type MasterRouteResponse,
} from '@lpg/shared/data-access';
import { MasterRouteDrawer } from './master-route-drawer';
import type { Landmark, PlaceChoice } from '../place-search';

const API = 'http://test/api/v1/route-management/master-routes';
const BRANCHES = [{ id: 'b1', name: 'Pune' }] as BranchResponse[];
const PUNE: PlaceChoice = {
  id: '18.52,73.85',
  label: 'Pune godown',
  latitude: 18.52,
  longitude: 73.85,
  pincode: '411001',
};
const LONAVALA: PlaceChoice = {
  ...PUNE,
  id: '18.75,73.4',
  label: 'Lonavala',
  latitude: 18.75,
  longitude: 73.4,
};

const EXISTING = {
  id: 'm1',
  branch_id: 'b1',
  name: 'Pune - Lonavala',
  start: { latitude: 18.52, longitude: 73.85, label: 'Pune godown' },
  end: { latitude: 18.75, longitude: 73.4, label: 'Lonavala' },
  via_points: [{ latitude: 18.6, longitude: 73.7, label: 'Talegaon' }],
  is_active: true,
} as unknown as MasterRouteResponse;

const ASHA = { id: 'c1', full_name: 'Asha Gas Stores' } as CustomerResponse;

function member(
  addressId: string,
  status: 'inside' | 'outside' | 'unchecked',
  distance: number | null = null,
): MasterRouteMemberResponse {
  return {
    address_id: addressId,
    customer_id: 'c1',
    customer_name: 'Asha Gas Stores',
    phone_number: '9000000000',
    line_1: `${addressId} Market Road`,
    range_status: status,
    distance_km: distance,
  };
}

interface Form {
  name: { (): string; set: (value: string) => void };
  start: { set: (value: PlaceChoice | null) => void };
  end: { set: (value: PlaceChoice | null) => void };
  byHand: { (): boolean; set: (value: boolean) => void };
  startLandmark: { (): Landmark; set: (value: Landmark) => void };
  endLandmark: { (): Landmark; set: (value: Landmark) => void };
  members: { (): MasterRouteMemberResponse[] };
  membersLoaded: () => boolean;
  offTheRoadText: () => string;
  notCheckedText: () => string;
  canSave: () => boolean;
  title: () => string;
  error: () => string | null;
  save: () => void;
  toggleByHand: () => void;
  onCustomerPicked: (customer: CustomerResponse | null) => void;
  onLandmarkChange: (which: 'start' | 'end', field: keyof Landmark, value: string) => void;
}

describe('MasterRouteDrawer', () => {
  function open(master: MasterRouteResponse | null = null) {
    TestBed.configureTestingModule({
      imports: [MasterRouteDrawer],
      providers: [
        provideHttpClient(withInterceptors([problemDetailsInterceptor])),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
      ],
    });
    const fixture = TestBed.createComponent(MasterRouteDrawer);
    fixture.componentRef.setInput('branches', BRANCHES);
    fixture.componentRef.setInput('master', master);
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    return {
      fixture,
      form: fixture.componentInstance as unknown as Form,
      http: TestBed.inject(HttpTestingController),
    };
  }

  function fill(form: Form): void {
    form.name.set('Pune - Lonavala');
    form.start.set(PUNE);
    form.end.set(LONAVALA);
  }

  afterEach(() => TestBed.inject(HttpTestingController).verify());

  describe('the route', () => {
    it('is a new master route when none is given, on the only branch', () => {
      const { form } = open();

      expect(form.title()).toBe('New master route');
      expect(form.canSave()).toBe(false);
    });

    it('needs a name, a start and an end before it can be saved', () => {
      const { form } = open();
      form.start.set(PUNE);
      form.end.set(LONAVALA);
      expect(form.canSave()).toBe(false);

      form.name.set('  ');
      expect(form.canSave()).toBe(false);

      form.name.set('Pune - Lonavala');
      expect(form.canSave()).toBe(true);
    });

    it('creates the master route from a name, a road and no customers', () => {
      const { form, http } = open();
      fill(form);

      form.save();

      const request = http.expectOne(API);
      expect(request.request.method).toBe('POST');
      expect(request.request.body).toEqual({
        branch_id: 'b1',
        name: 'Pune - Lonavala',
        start: { latitude: 18.52, longitude: 73.85, label: 'Pune godown' },
        end: { latitude: 18.75, longitude: 73.4, label: 'Lonavala' },
        via_points: [],
        address_ids: [],
      });
    });

    it('names the route, not its id, when the server cannot find it', () => {
      const { form, http } = open(EXISTING);
      http.expectOne(`${API}/m1`).flush(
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

    it('says why a name is refused', () => {
      const { fixture, form, http } = open();
      fill(form);

      form.save();
      http.expectOne(API).flush(
        {
          error_code: 'VALIDATION_FAILED',
          title: 'Validation failed',
          detail: 'Another master route already has this name.',
          status: 422,
        },
        { status: 422, statusText: 'Unprocessable' },
      );
      fixture.detectChanges();

      expect(form.error()).toBeTruthy();
      expect(form.canSave()).toBe(true);
    });
  });

  describe('a Start or End typed as a landmark', () => {
    function byHand(form: Form): void {
      form.name.set('Kondhwa run');
      form.toggleByHand();
    }

    it('saves with just a name when place search could not be used', () => {
      const { form, http } = open();
      byHand(form);
      form.onLandmarkChange('start', 'place', 'Kondhwa');
      form.onLandmarkChange('start', 'city', 'Pune');
      form.onLandmarkChange('end', 'place', '  Pimpri   Chinchwad ');

      expect(form.canSave()).toBe(true);
      form.save();

      const body = http.expectOne(API).request.body;
      expect(body.start).toEqual({ label: 'Kondhwa, Pune' });
      expect(body.end).toEqual({ label: 'Pimpri Chinchwad' });
    });

    it('keeps a pasted map position with the landmark', () => {
      const { form, http } = open();
      byHand(form);
      form.onLandmarkChange('start', 'place', 'Kondhwa');
      form.onLandmarkChange('start', 'coordinates', '18.4636, 73.8903');
      form.onLandmarkChange('end', 'place', 'Pimpri');

      form.save();

      expect(http.expectOne(API).request.body.start).toEqual({
        latitude: 18.4636,
        longitude: 73.8903,
        label: 'Kondhwa',
      });
    });

    it('cannot be saved with a map position that is not a latitude and longitude', () => {
      const { form } = open();
      byHand(form);
      form.onLandmarkChange('start', 'place', 'Kondhwa');
      form.onLandmarkChange('end', 'place', 'Pimpri');
      expect(form.canSave()).toBe(true);

      form.onLandmarkChange('start', 'coordinates', 'near the temple');

      expect(form.canSave()).toBe(false);
    });

    it('needs a name for each end', () => {
      const { form } = open();
      byHand(form);
      form.onLandmarkChange('start', 'place', 'Kondhwa');

      expect(form.canSave()).toBe(false);
    });

    it('starts from the places already chosen, so nothing is lost', () => {
      const { form } = open();
      form.start.set(PUNE);

      form.toggleByHand();

      expect(form.byHand()).toBe(true);
      expect(form.startLandmark()).toEqual({
        place: 'Pune godown',
        city: '',
        coordinates: '18.52, 73.85',
      });
    });

    it('shows a saved route whose Start is not on the map as a landmark', () => {
      const unlocated = {
        ...EXISTING,
        start: { label: 'Kondhwa, Pune' },
      } as unknown as MasterRouteResponse;
      const { form, http } = open(unlocated);
      http.expectOne(`${API}/m1`).flush({ master_route: unlocated, members: [] });

      expect(form.byHand()).toBe(true);
      expect(form.startLandmark().place).toBe('Kondhwa, Pune');
      expect(form.startLandmark().coordinates).toBe('');
    });
  });

  describe('the customers on the route', () => {
    function pickAsha(
      form: Form,
      http: HttpTestingController,
      items: MasterRouteMemberResponse[],
    ): void {
      form.onCustomerPicked(ASHA);
      http.expectOne(`${API}/check-customers`).flush({ items });
    }

    it("adds a picked customer's addresses with where each sits against the road", () => {
      const { form, http } = open();
      fill(form);

      form.onCustomerPicked(ASHA);

      const request = http.expectOne(`${API}/check-customers`);
      expect(request.request.body).toEqual({
        start: { latitude: 18.52, longitude: 73.85, label: 'Pune godown' },
        end: { latitude: 18.75, longitude: 73.4, label: 'Lonavala' },
        via_points: [],
        customer_ids: ['c1'],
      });
      request.flush({ items: [member('a1', 'inside', 0.4), member('a2', 'inside', 1.1)] });

      expect(form.members().map((m) => m.address_id)).toEqual(['a1', 'a2']);
      expect(form.offTheRoadText()).toBe('');
    });

    it('scrolls the form down to the list when a customer is added', () => {
      const { fixture, form, http } = open();
      fill(form);
      fixture.detectChanges();
      const fields = (
        fixture.componentInstance as unknown as { fields: () => { nativeElement: HTMLElement } }
      ).fields().nativeElement;
      fields.scrollTo = jest.fn();

      pickAsha(form, http, [member('a1', 'inside', 0.4)]);
      fixture.detectChanges();

      expect(fields.scrollTo).toHaveBeenCalledWith(expect.objectContaining({ behavior: 'smooth' }));
    });

    it('scrolls again once the table has drawn its rows and the form has grown', () => {
      jest.useFakeTimers();
      try {
        const { fixture, form, http } = open();
        fill(form);
        fixture.detectChanges();
        const fields = (
          fixture.componentInstance as unknown as { fields: () => { nativeElement: HTMLElement } }
        ).fields().nativeElement;
        fields.scrollTo = jest.fn();

        pickAsha(form, http, [member('a1', 'inside', 0.4)]);
        fixture.detectChanges();
        (fields.scrollTo as jest.Mock).mockClear();
        jest.advanceTimersByTime(400);

        expect(fields.scrollTo).toHaveBeenCalledTimes(1);
      } finally {
        jest.useRealTimers();
      }
    });

    it('can ask before the road is chosen, and then nothing is checked', () => {
      const { form, http } = open();

      form.onCustomerPicked(ASHA);

      const body = http.expectOne(`${API}/check-customers`).request.body;
      expect(body.start).toBeUndefined();
      expect(body.end).toBeUndefined();
    });

    it('warns which customers are away from the road, and still lets the route be saved', () => {
      const { form, http } = open();
      fill(form);

      pickAsha(form, http, [member('a1', 'inside', 0.4), member('a2', 'outside', 7.42)]);

      expect(form.offTheRoadText()).toBe(
        '1 address is away from the road between Start and End: Asha Gas Stores (7.4 km). ' +
          'You can still keep them on this route.',
      );
      expect(form.canSave()).toBe(true);
    });

    it('says an address with no map pin could not be checked', () => {
      const { form, http } = open();
      fill(form);

      pickAsha(form, http, [member('a1', 'unchecked')]);

      expect(form.notCheckedText()).toContain('1 address could not be checked');
      expect(form.offTheRoadText()).toBe('');
    });

    it('does not list an address twice when its customer is picked again', () => {
      const { form, http } = open();
      fill(form);
      pickAsha(form, http, [member('a1', 'inside', 0.4)]);

      pickAsha(form, http, [member('a1', 'inside', 0.4), member('a2', 'inside', 1)]);

      expect(form.members().map((m) => m.address_id)).toEqual(['a1', 'a2']);
    });

    it('looks at the customers again when the road changes', () => {
      const { fixture, form, http } = open();
      fill(form);
      pickAsha(form, http, [member('a1', 'inside', 0.4)]);

      form.end.set({ ...LONAVALA, latitude: 19.5, longitude: 74.2, id: '19.5,74.2' });
      fixture.detectChanges();

      const request = http.expectOne(`${API}/check-customers`);
      expect(request.request.body.address_ids).toEqual(['a1']);
      expect(request.request.body.end.latitude).toBe(19.5);
      request.flush({ items: [member('a1', 'outside', 12.3)] });
      expect(form.members()[0]?.range_status).toBe('outside');
    });

    it('does not look again while only the name of a landmark is typed', () => {
      const { fixture, form, http } = open();
      fill(form);
      pickAsha(form, http, [member('a1', 'inside', 0.4)]);
      form.toggleByHand();
      fixture.detectChanges();
      http.match(`${API}/check-customers`);

      form.onLandmarkChange('start', 'place', 'Pune godown 2');
      fixture.detectChanges();

      http.expectNone(`${API}/check-customers`);
    });

    it('saves the customers with the route', () => {
      const { form, http } = open();
      fill(form);
      pickAsha(form, http, [member('a1', 'inside', 0.4), member('a2', 'outside', 5)]);

      form.save();

      expect(http.expectOne(API).request.body.address_ids).toEqual(['a1', 'a2']);
    });

    it('keeps a customer off the route once removed', () => {
      const { form, http } = open();
      fill(form);
      pickAsha(form, http, [member('a1', 'inside', 0.4), member('a2', 'outside', 5)]);

      (form as unknown as { removeMember: (m: MasterRouteMemberResponse) => void }).removeMember(
        member('a2', 'outside'),
      );
      form.save();

      expect(http.expectOne(API).request.body.address_ids).toEqual(['a1']);
    });

    it('says why the customers could not be looked up', () => {
      const { form, http } = open();
      fill(form);

      form.onCustomerPicked(ASHA);
      http
        .expectOne(`${API}/check-customers`)
        .flush(
          { error_code: 'INTERNAL', title: 'Error', detail: 'Try again.', status: 500 },
          { status: 500, statusText: 'Server error' },
        );

      expect(form.error()).toBeTruthy();
      expect(form.members()).toEqual([]);
    });
  });

  describe('changing a master route', () => {
    it('shows the route and the customers already on it, and saves with a PUT', () => {
      const { form, http } = open(EXISTING);
      expect(form.membersLoaded()).toBe(false);
      expect(form.canSave()).toBe(false);

      http
        .expectOne(`${API}/m1`)
        .flush({ master_route: EXISTING, members: [member('a1', 'inside', 0.4)] });

      expect(form.title()).toBe('Edit master route');
      expect(form.name()).toBe('Pune - Lonavala');
      expect(form.members().map((m) => m.address_id)).toEqual(['a1']);
      expect(form.membersLoaded()).toBe(true);

      form.name.set('Pune - Lonavala (new)');
      form.save();

      const request = http.expectOne(`${API}/m1`);
      expect(request.request.method).toBe('PUT');
      expect(request.request.body.name).toBe('Pune - Lonavala (new)');
      expect(request.request.body.via_points).toEqual(EXISTING.via_points);
      expect(request.request.body.address_ids).toEqual(['a1']);
    });

    it('cannot be saved until its customers have loaded, so none are lost', () => {
      const { form, http } = open(EXISTING);

      form.save();
      http.expectNone((request) => request.method === 'PUT');

      http.expectOne(`${API}/m1`).flush({ master_route: EXISTING, members: [] });
      expect(form.canSave()).toBe(true);
    });
  });
});
