import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { firstValueFrom } from 'rxjs';
import { ApiConfiguration, type BranchResponse } from '@lpg/shared/data-access';
import type { PlaceChoice } from '../place-search';
import { cutoffInstant, NewRouteDrawer, parsePincodes } from './new-route-drawer';

const API = 'http://test/api/v1/route-management';

describe('parsePincodes', () => {
  it('reads six-digit pincodes split on commas, spaces or semicolons', () => {
    expect(parsePincodes('411001, 411002;411003 411001')).toEqual({
      valid: ['411001', '411002', '411003'],
      invalid: [],
    });
  });

  it('names what is not a pincode', () => {
    expect(parsePincodes('411001, 41100, abc, 011001')).toEqual({
      valid: ['411001'],
      invalid: ['41100', 'abc', '011001'],
    });
  });

  it('has nothing for empty text', () => {
    expect(parsePincodes('  ')).toEqual({ valid: [], invalid: [] });
  });
});

describe('cutoffInstant', () => {
  it('is the route day at that time in India', () => {
    const day = new Date(2026, 11, 14);
    const time = new Date(2026, 0, 1, 9, 5);

    expect(cutoffInstant(day, time)).toBe('2026-12-14T09:05:00+05:30');
  });

  it('is nothing without a time', () => {
    expect(cutoffInstant(new Date(2026, 11, 14), null)).toBeNull();
  });
});

describe('NewRouteDrawer', () => {
  const branches = [{ id: 'b1', name: 'Main' }] as BranchResponse[];
  const drivers = [{ id: 'd1', label: 'Asha', disabled: false }];
  const vehicles = [{ id: 'v1', label: 'Tempo (MH12)', disabled: false }];

  function open() {
    TestBed.configureTestingModule({
      imports: [NewRouteDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
      ],
    });
    const fixture = TestBed.createComponent(NewRouteDrawer);
    fixture.componentRef.setInput('branches', branches);
    fixture.componentRef.setInput('drivers', drivers);
    fixture.componentRef.setInput('vehicles', vehicles);
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    const component = fixture.componentInstance as unknown as {
      search: (
        query: string,
      ) => ReturnType<NewRouteDrawer['visible']> extends never
        ? never
        : import('rxjs').Observable<readonly PlaceChoice[]>;
      byHand: { (): boolean };
      searchNote: { (): string | null };
      canSave: { (): boolean };
      start: { set: (place: PlaceChoice) => void };
      end: { set: (place: PlaceChoice) => void };
      driverId: { set: (id: string) => void };
      vehicleId: { set: (id: string) => void };
      save: () => void;
    };
    return { fixture, component, http: TestBed.inject(HttpTestingController) };
  }

  const place = (label: string, latitude: number): PlaceChoice => ({
    id: `${latitude},73.8`,
    label,
    latitude,
    longitude: 73.8,
    pincode: '411001',
  });

  it('asks nothing of the server for fewer than three letters', async () => {
    const { component, http } = open();

    const found = await firstValueFrom(component.search('lo'));

    expect(found).toEqual([]);
    http.expectNone((r) => r.url === `${API}/places`);
  });

  it('returns the places the server suggests', async () => {
    const { component, http } = open();

    const pending = firstValueFrom(component.search('lonavala'));
    const request = http.expectOne((r) => r.url === `${API}/places`);
    expect(request.request.params.get('q')).toBe('lonavala');
    request.flush({
      attribution: 'Search by LocationIQ.com',
      items: [{ label: 'Lonavala, Pune', latitude: 18.75, longitude: 73.4, pincode: '410401' }],
    });

    expect(await pending).toEqual([
      {
        id: '18.75,73.4',
        label: 'Lonavala, Pune',
        latitude: 18.75,
        longitude: 73.4,
        pincode: '410401',
      },
    ]);
  });

  it('switches to typing the places by hand when the day’s searches are used up', async () => {
    const { component, http } = open();

    const pending = firstValueFrom(component.search('lonavala'));
    http
      .expectOne((r) => r.url === `${API}/places`)
      .flush(
        { error_code: 'PLACE_SEARCH_LIMIT_REACHED', title: 'Limit', detail: 'Limit', status: 429 },
        { status: 429, statusText: 'Too Many Requests' },
      );

    expect(await pending).toEqual([]);
    expect(component.byHand()).toBe(true);
    expect(component.searchNote()).toContain('used up');
  });

  it('cannot be saved until the road, driver and van are chosen', () => {
    const { component } = open();
    expect(component.canSave()).toBe(false);

    component.start.set(place('Godown', 18.5));
    component.end.set(place('Lonavala', 18.75));
    component.driverId.set('d1');
    expect(component.canSave()).toBe(false);

    component.vehicleId.set('v1');
    expect(component.canSave()).toBe(true);
  });

  it('creates the route with the road, corridor and pincodes', () => {
    const { component, http } = open();
    component.start.set(place('Godown', 18.5));
    component.end.set(place('Lonavala', 18.75));
    component.driverId.set('d1');
    component.vehicleId.set('v1');

    component.save();

    const request = http.expectOne(`${API}/routes`);
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toMatchObject({
      branch_id: 'b1',
      driver_id: 'd1',
      vehicle_id: 'v1',
      start: { latitude: 18.5, longitude: 73.8, label: 'Godown' },
      end: { latitude: 18.75, longitude: 73.8, label: 'Lonavala' },
      corridor_km: 3,
      covered_pincodes: [],
      cutoff_at: null,
    });
  });

  it('greys out a driver and van with an open trip on the chosen day only', () => {
    const { fixture, component, http } = open();
    const view = component as unknown as {
      driverChoices: () => { id: string; label: string; disabled: boolean }[];
      vehicleChoices: () => { disabled: boolean }[];
    };
    fixture.detectChanges();

    const asked = http.match((r) => r.url === 'http://test/api/v1/routes');
    const day = asked[asked.length - 1]?.request.params.get('date_from');
    expect(day).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    asked.forEach((r) =>
      r.flush({
        items: [{ id: 't', driver_id: 'd1', vehicle_id: 'v1', status: 'planned' }],
        total: 1,
        page: 1,
        page_size: 100,
      }),
    );
    fixture.detectChanges();

    expect(view.driverChoices()[0]).toMatchObject({
      label: 'Asha (on a trip that day)',
      disabled: true,
    });
    expect(view.vehicleChoices()[0]?.disabled).toBe(true);
  });
});
