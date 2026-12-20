import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { ApiConfiguration, AuthService, type RouteResponse } from '@lpg/shared/data-access';
import { SettleTripDrawer, type CountRow } from './settle-trip-drawer';

const API = 'http://test/api/v1';
const VEHICLE = 'v1';
const BALANCE = `${API}/inventory-locations/vehicle/${VEHICLE}/balance`;
const RECORDS = `${API}/inventory-locations/vehicle/${VEHICLE}/reconciliation-records`;

const route = {
  id: 'r1',
  vehicle_id: VEHICLE,
  date: '2026-12-18T04:00:00Z',
  plan: { number: 'RT-20261218-02' },
  loaded_lines: [{ cylinder_type_id: 't19', quantity: 8 }],
} as unknown as RouteResponse;

function record(over: Record<string, unknown> = {}) {
  return {
    id: 'rec1',
    cylinder_type_id: 't19',
    status: 'filled',
    expected_quantity: 2,
    actual_quantity: 2,
    variance: 0,
    recorded_by: 'u-counter',
    recorded_at: '2026-12-18T12:00:00Z',
    state: 'pending',
    ...over,
  };
}

describe('SettleTripDrawer', () => {
  function open(permissions: string[], userId = 'u-me') {
    TestBed.configureTestingModule({
      imports: [SettleTripDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([]),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        {
          provide: AuthService,
          useValue: { principal: () => ({ userId, permissions: new Set(permissions) }) },
        },
      ],
    });
    const fixture = TestBed.createComponent(SettleTripDrawer);
    fixture.componentRef.setInput('route', route);
    fixture.componentRef.setInput('cylinderNames', new Map([['t19', '19 kg Commercial']]));
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    const component = fixture.componentInstance as unknown as {
      step: () => 'count' | 'approve' | 'settle';
      rows: () => CountRow[];
      canApproveAny: () => boolean;
      waitingOnSomeoneElse: () => boolean;
      setActual: (row: CountRow, value: number | null) => void;
      submitCount: () => void;
      approveAll: () => void;
      settle: () => void;
    };
    return { fixture, component, http };
  }

  function answer(http: HttpTestingController, balances: unknown[], records: unknown[]): void {
    http.expectOne(BALANCE).flush({ balances });
    http.expectOne((r) => r.url === RECORDS).flush({ items: records });
  }

  it('starts at the count, pre-filled with what the books show', () => {
    const { component, http } = open(['inventory:load']);
    answer(http, [{ cylinder_type_id: 't19', status: 'filled', quantity: 2 }], []);

    expect(component.step()).toBe('count');
    expect(component.rows()).toEqual([
      { cylinderTypeId: 't19', status: 'filled', name: '19 kg Commercial', recorded: 2, actual: 2 },
    ]);
  });

  it('adds a filled row for a loaded type the van has no stock line for', () => {
    const { component, http } = open(['inventory:load']);
    answer(http, [], []);

    expect(component.rows().map((r) => [r.name, r.status, r.recorded])).toEqual([
      ['19 kg Commercial', 'filled', 0],
    ]);
  });

  it('sends one count per row', () => {
    const { component, http } = open(['inventory:load']);
    answer(http, [{ cylinder_type_id: 't19', status: 'filled', quantity: 2 }], []);
    component.setActual(component.rows()[0], 1);

    component.submitCount();

    const request = http.expectOne(RECORDS);
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({
      cylinder_type_id: 't19',
      status: 'filled',
      actual_quantity: 1,
    });
  });

  it('moves to approval while a count is waiting', () => {
    const { component, http } = open(['reconciliation:approve']);
    answer(http, [], [record()]);

    expect(component.step()).toBe('approve');
  });

  it('lets a manager who did not count approve it', () => {
    const { component, http } = open(['reconciliation:approve']);
    answer(http, [], [record()]);

    expect(component.canApproveAny()).toBe(true);
    component.approveAll();

    expect(http.expectOne(`${API}/reconciliation-records/rec1/approve`).request.method).toBe(
      'POST',
    );
  });

  it('does not let the person who counted approve their own count', () => {
    const { component, http } = open(['reconciliation:approve'], 'u-counter');
    answer(http, [], [record()]);

    expect(component.canApproveAny()).toBe(false);
    expect(component.waitingOnSomeoneElse()).toBe(true);
  });

  it('does not offer approval without the permission', () => {
    const { component, http } = open(['inventory:load']);
    answer(http, [], [record()]);

    expect(component.canApproveAny()).toBe(false);
  });

  it('settles once the latest count is approved', () => {
    const { component, http } = open(['inventory:load']);
    answer(http, [], [record({ state: 'approved' })]);

    expect(component.step()).toBe('settle');
    component.settle();

    expect(http.expectOne(`${API}/routes/r1/reconcile`).request.method).toBe('POST');
  });

  it('asks for a new count when the approval is from before the trip', () => {
    const { component, http } = open(['inventory:load']);
    answer(http, [], [record({ state: 'approved', recorded_at: '2026-12-15T12:00:00Z' })]);

    expect(component.step()).toBe('count');
  });

  it('accepts a count recorded the evening of the trip day, settled next morning', () => {
    const { component, http } = open(['inventory:load']);
    answer(http, [], [record({ state: 'approved', recorded_at: '2026-12-18T16:00:00Z' })]);

    expect(component.step()).toBe('settle');
  });
});
