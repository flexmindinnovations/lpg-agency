import type { MasterRouteResponse, RouteResponse } from '@lpg/shared/data-access';
import { crewForOrder, indiaDay, pincodeOfAddress, plannedTripForOrder } from './trip-crew';

const point = { label: 'x', latitude: 18, longitude: 73 };

function master(over: Partial<MasterRouteResponse> = {}): MasterRouteResponse {
  return {
    id: 'm1',
    name: 'Chakan run',
    branch_id: 'b1',
    is_active: true,
    corridor_km: 3,
    start: point,
    end: point,
    version: 1,
    covered_pincodes: ['410501'],
    default_driver_id: 'd1',
    default_vehicle_id: 'v1',
    ...over,
  } as MasterRouteResponse;
}

const order = {
  branch_id: 'b1',
  delivery_address: { address_line: 'chakan market yard, chakan, Pune, Maharashtra, 410501' },
};
const free = () => true;

describe('pincodeOfAddress', () => {
  it('takes the pincode at the end of the address', () => {
    expect(pincodeOfAddress('Shop 4, Pune, Maharashtra, 410501')).toBe('410501');
  });

  it('takes the last six digits when a house number looks like one', () => {
    expect(pincodeOfAddress('123456 Lane, Pune 410501')).toBe('410501');
  });

  it('ignores longer digit runs such as a phone number', () => {
    expect(pincodeOfAddress('Call 9822012345, Pune')).toBeNull();
  });

  it('is null when there is none', () => {
    expect(pincodeOfAddress('Chakan')).toBeNull();
  });
});

describe('crewForOrder', () => {
  it('gives the default crew of the master route that serves the pincode', () => {
    expect(crewForOrder(order, [master()], free)).toEqual({
      driverId: 'd1',
      vehicleId: 'v1',
      routeName: 'Chakan run',
    });
  });

  it('gives nothing for another pincode, branch or an inactive route', () => {
    expect(crewForOrder(order, [master({ covered_pincodes: ['411001'] })], free)).toBeNull();
    expect(crewForOrder(order, [master({ branch_id: 'b2' })], free)).toBeNull();
    expect(crewForOrder(order, [master({ is_active: false })], free)).toBeNull();
  });

  it('gives nothing when the route has no default driver or van', () => {
    expect(crewForOrder(order, [master({ default_driver_id: null })], free)).toBeNull();
    expect(crewForOrder(order, [master({ default_vehicle_id: null })], free)).toBeNull();
  });

  it('skips a crew that is already on a trip', () => {
    expect(crewForOrder(order, [master()], () => false)).toBeNull();
  });

  it('fills in nothing when two routes with different crews serve the pincode', () => {
    const other = master({ id: 'm2', name: 'Other', default_driver_id: 'd2' });
    expect(crewForOrder(order, [master(), other], free)).toBeNull();
  });

  it('fills in the crew when two routes share it', () => {
    const same = master({ id: 'm2', name: 'Same crew' });
    expect(crewForOrder(order, [master(), same], free)?.driverId).toBe('d1');
  });

  it('gives nothing for an address with no pincode', () => {
    const noPin = { ...order, delivery_address: { address_line: 'Chakan' } };
    expect(crewForOrder(noPin, [master()], free)).toBeNull();
  });
});

describe('plannedTripForOrder', () => {
  const waiting = { ...order, requested_date: '2026-12-16T00:00:00Z' };

  function trip(over: Partial<RouteResponse> = {}): RouteResponse {
    return {
      id: 'r1',
      branch_id: 'b1',
      date: '2026-12-16',
      driver_id: 'd1',
      vehicle_id: 'v1',
      status: 'planned',
      version: 1,
      tenant_id: 't1',
      plan: { number: 'RT-1', covered_pincodes: ['410501'] },
      ...over,
    } as RouteResponse;
  }

  it('gives the planned trip of that day that serves the pincode', () => {
    expect(plannedTripForOrder(waiting, [trip()])?.id).toBe('r1');
  });

  it('skips a trip that is loaded, on another day or branch, or serves another pincode', () => {
    expect(plannedTripForOrder(waiting, [trip({ status: 'loaded' })])).toBeNull();
    expect(plannedTripForOrder(waiting, [trip({ date: '2026-12-17' })])).toBeNull();
    expect(plannedTripForOrder(waiting, [trip({ branch_id: 'b2' })])).toBeNull();
    expect(
      plannedTripForOrder(waiting, [
        trip({ plan: { number: 'RT-1', covered_pincodes: ['411001'] } } as Partial<RouteResponse>),
      ]),
    ).toBeNull();
  });

  it('reads the day of the order in India time, as trips are planned', () => {
    // Midnight in India is 18:30 the evening before in UTC.
    const midnight = { ...waiting, requested_date: '2026-12-15T18:30:00Z' };
    expect(indiaDay(midnight.requested_date)).toBe('2026-12-16');
    expect(plannedTripForOrder(midnight, [trip()])?.id).toBe('r1');
    const lateEvening = { ...waiting, requested_date: '2026-12-16T19:00:00Z' };
    expect(plannedTripForOrder(lateEvening, [trip()])).toBeNull();
  });

  it('picks none when two trips serve the pincode', () => {
    expect(plannedTripForOrder(waiting, [trip(), trip({ id: 'r2' })])).toBeNull();
  });

  it('gives nothing for a trip planned the old way, with no plan', () => {
    expect(plannedTripForOrder(waiting, [trip({ plan: null })])).toBeNull();
  });
});
