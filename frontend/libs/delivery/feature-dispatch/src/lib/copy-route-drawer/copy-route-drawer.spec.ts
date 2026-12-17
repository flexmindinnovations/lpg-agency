import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ApiConfiguration, type RouteResponse } from '@lpg/shared/data-access';
import { CopyRouteDrawer } from './copy-route-drawer';

const API = 'http://test/api/v1/route-management';

describe('CopyRouteDrawer', () => {
  const route = { id: 'r1', plan: { number: 'RT-20261214-01' } } as unknown as RouteResponse;

  function open() {
    TestBed.configureTestingModule({
      imports: [CopyRouteDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
      ],
    });
    const fixture = TestBed.createComponent(CopyRouteDrawer);
    fixture.componentRef.setInput('route', route);
    fixture.componentRef.setInput('drivers', [{ id: 'd2', label: 'Ravi', disabled: false }]);
    fixture.componentRef.setInput('vehicles', [{ id: 'v2', label: 'Tempo', disabled: false }]);
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    const component = fixture.componentInstance as unknown as {
      title: () => string;
      day: { (): Date; set: (day: Date) => void };
      driverId: { set: (id: string | null) => void };
      save: () => void;
    };
    return { fixture, component, http: TestBed.inject(HttpTestingController) };
  }

  it('is named for the route it copies', () => {
    const { component } = open();

    expect(component.title()).toBe('Copy RT-20261214-01');
  });

  it('starts on tomorrow', () => {
    const { component } = open();
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);

    expect(component.day().toDateString()).toBe(tomorrow.toDateString());
  });

  it('copies with the same crew unless another is chosen', () => {
    const { component, http } = open();
    component.day.set(new Date(2026, 11, 15));

    component.save();

    const request = http.expectOne(`${API}/routes/r1/copy`);
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({
      route_date: '2026-12-15',
      driver_id: null,
      vehicle_id: null,
    });
  });

  it('sends the chosen driver', () => {
    const { component, http } = open();
    component.day.set(new Date(2026, 11, 15));
    component.driverId.set('d2');

    component.save();

    expect(http.expectOne(`${API}/routes/r1/copy`).request.body.driver_id).toBe('d2');
  });

  it('says why when the crew is already on an open trip', () => {
    const { fixture, component, http } = open();

    component.save();
    http.expectOne(`${API}/routes/r1/copy`).flush(
      {
        error_code: 'DRIVER_ALREADY_ON_TRIP',
        title: 'Busy',
        detail: 'This driver is already on a trip.',
        status: 409,
      },
      { status: 409, statusText: 'Conflict' },
    );
    fixture.detectChanges();

    expect(
      (fixture.componentInstance as unknown as { error: () => string | null }).error(),
    ).toBeTruthy();
  });

  describe('who is busy on the day of the copy', () => {
    const ROUTES = 'http://test/api/v1/routes';
    const source = {
      id: 'r1',
      plan: { number: 'RT-1' },
      driver_id: 'd1',
      vehicle_id: 'v1',
    } as unknown as RouteResponse;

    function openOn(day: Date, trips: unknown[]) {
      const opened = open();
      opened.fixture.componentRef.setInput('route', source);
      opened.fixture.componentRef.setInput('drivers', [
        { id: 'd1', label: 'Asha', disabled: false },
        { id: 'd2', label: 'Ravi', disabled: false },
      ]);
      opened.component.day.set(day);
      opened.fixture.detectChanges();
      opened.http
        .match((r) => r.url === ROUTES)
        .forEach((r) => r.flush({ items: trips, total: trips.length, page: 1, page_size: 100 }));
      opened.fixture.detectChanges();
      return opened;
    }

    type Busy = {
      driverChoices: () => { id: string; disabled: boolean }[];
      sameCrewNote: () => string | null;
      driverId: { set: (id: string | null) => void };
      save: () => void;
    };

    it('asks for the trips of the chosen day only', () => {
      const { fixture, component, http } = open();
      component.day.set(new Date(2026, 11, 20));
      fixture.detectChanges();

      const asked = http.match((r) => r.url === ROUTES);
      const last = asked[asked.length - 1]?.request.params;
      expect(last?.get('date_from')).toBe('2026-12-20');
      expect(last?.get('date_to')).toBe('2026-12-20');
    });

    it('greys out a driver with an open trip that day, and no one else', () => {
      const { fixture } = openOn(new Date(2026, 11, 20), [
        { id: 't', driver_id: 'd2', vehicle_id: 'v9', status: 'planned' },
      ]);
      const view = fixture.componentInstance as unknown as Busy;

      expect(view.driverChoices().map((d) => [d.id, d.disabled])).toEqual([
        ['d1', false],
        ['d2', true],
      ]);
    });

    it('warns and refuses to copy while the kept driver is busy that day', () => {
      const { fixture, http } = openOn(new Date(2026, 11, 20), [
        { id: 't', driver_id: 'd1', vehicle_id: 'v9', status: 'loaded' },
      ]);
      const view = fixture.componentInstance as unknown as Busy;

      expect(view.sameCrewNote()).toBe(
        'The same driver already has a trip that day. Choose another driver.',
      );
      view.save();
      http.expectNone(`${API}/routes/r1/copy`);
    });

    it('lets the copy go once another driver is chosen', () => {
      const { fixture, http } = openOn(new Date(2026, 11, 20), [
        { id: 't', driver_id: 'd1', vehicle_id: 'v9', status: 'loaded' },
      ]);
      const view = fixture.componentInstance as unknown as Busy;

      view.driverId.set('d2');
      view.save();

      expect(view.sameCrewNote()).toBeNull();
      expect(http.expectOne(`${API}/routes/r1/copy`).request.body.driver_id).toBe('d2');
    });
  });
});
