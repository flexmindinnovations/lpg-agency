import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ApiConfiguration, type MasterRouteResponse } from '@lpg/shared/data-access';
import { StartRouteDrawer } from './start-route-drawer';

const API = 'http://test/api/v1/route-management/master-routes';

function master(overrides: Partial<MasterRouteResponse> = {}): MasterRouteResponse {
  return {
    id: 'm1',
    name: 'Pune - Lonavala',
    start: { latitude: 18.52, longitude: 73.85, label: 'Pune godown' },
    end: { latitude: 18.75, longitude: 73.4, label: 'Lonavala' },
    cutoff_time: '09:30:00',
    is_active: true,
    ...overrides,
  } as MasterRouteResponse;
}

interface Form {
  masterChoices: () => { id: string; label: string }[];
  masterId: () => string | null;
  driverId: { (): string | null; set: (value: string | null) => void };
  vehicleId: { (): string | null; set: (value: string | null) => void };
  day: { set: (day: Date) => void };
  canSave: () => boolean;
  error: () => string | null;
  onMasterChange: (id: string | null) => void;
  planOneOff: () => void;
  visible: () => boolean;
  save: () => void;
}

describe('StartRouteDrawer', () => {
  function open(masters: MasterRouteResponse[]) {
    TestBed.configureTestingModule({
      imports: [StartRouteDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
      ],
    });
    const fixture = TestBed.createComponent(StartRouteDrawer);
    fixture.componentRef.setInput('masters', masters);
    fixture.componentRef.setInput('drivers', [
      { id: 'd1', label: 'Ravi', disabled: false },
      { id: 'd2', label: 'Sunil', disabled: false },
    ]);
    fixture.componentRef.setInput('vehicles', [{ id: 'v1', label: 'Tempo', disabled: false }]);
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    const form = fixture.componentInstance as unknown as Form;
    form.day.set(new Date(2026, 11, 16));
    return { fixture, form, http: TestBed.inject(HttpTestingController) };
  }

  it('hands over to the one-off road form, closing itself', () => {
    const { fixture, form } = open([master()]);
    const handedOver = jest.fn();
    fixture.componentInstance.oneOff.subscribe(handedOver);

    form.planOneOff();

    expect(handedOver).toHaveBeenCalledTimes(1);
    expect(form.visible()).toBe(false);
  });

  it('picks the master route, and leaves the driver and van to choose', () => {
    const { form } = open([master()]);

    expect(form.masterId()).toBe('m1');
    expect(form.driverId()).toBeNull();
    expect(form.vehicleId()).toBeNull();
    expect(form.canSave()).toBe(false);
  });

  it('picks the only master route by itself, and asks when there are several', () => {
    expect(open([master()]).form.masterId()).toBe('m1');
    TestBed.resetTestingModule();
    expect(open([master(), master({ id: 'm2' })]).form.masterId()).toBeNull();
  });

  it('needs a master route, a driver and a van', () => {
    const { form } = open([master(), master({ id: 'm2' })]);
    expect(form.canSave()).toBe(false);

    form.onMasterChange('m1');
    expect(form.canSave()).toBe(false); // no driver or van yet

    form.driverId.set('d2');
    expect(form.canSave()).toBe(false); // no van yet

    form.vehicleId.set('v1');
    expect(form.canSave()).toBe(true);

    form.onMasterChange('m2'); // another route keeps the driver and van picked
    expect(form.canSave()).toBe(true);
  });

  it('starts the day with only the date, the driver and the van', () => {
    const { form, http } = open([master()]);
    form.driverId.set('d1');
    form.vehicleId.set('v1');

    form.save();

    const request = http.expectOne(`${API}/m1/start`);
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({
      route_date: '2026-12-16',
      driver_id: 'd1',
      vehicle_id: 'v1',
    });
  });

  it('says why a driver cannot be used', () => {
    const { fixture, form, http } = open([master()]);
    form.driverId.set('d1');
    form.vehicleId.set('v1');

    form.save();
    http.expectOne(`${API}/m1/start`).flush(
      {
        error_code: 'DRIVER_ALREADY_ON_TRIP',
        title: 'Busy',
        detail: 'This driver is already on a trip.',
        status: 409,
      },
      { status: 409, statusText: 'Conflict' },
    );
    fixture.detectChanges();

    expect(form.error()).toBeTruthy();
  });

  it('names each route in the list by its name and the first part of its places', () => {
    const long = master({
      name: 'Route 1',
      start: { latitude: 18.49, longitude: 73.88, label: 'Kondhwa Marg, Wanawadi, Pune, India' },
      end: { latitude: 18.51, longitude: 73.89, label: 'Gurudwara Guru Nanak Darbar, Pune Camp' },
    });
    const { form } = open([long]);

    expect(form.masterChoices().map((choice) => choice.label)).toEqual([
      'Route 1 · Kondhwa Marg to Gurudwara Guru Nanak Darbar',
    ]);
  });
});
