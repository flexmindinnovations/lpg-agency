import type { MasterRouteResponse } from '@lpg/shared/data-access';
import { crewForOrder, pincodeOfAddress } from './trip-crew';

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
