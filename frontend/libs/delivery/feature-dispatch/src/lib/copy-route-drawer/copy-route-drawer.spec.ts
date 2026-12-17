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
});
