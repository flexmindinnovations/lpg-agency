import type { MasterRouteResponse } from '@lpg/shared/data-access';

/** The crew a master route runs with by default. */
export interface TripCrew {
  readonly driverId: string;
  readonly vehicleId: string;
  /** The master route it came from, for the note under the fields. */
  readonly routeName: string;
}

/** The last six-digit pincode in an address line, or null. */
export function pincodeOfAddress(addressLine: string): string | null {
  const found = addressLine.match(/(?<!\d)[1-9]\d{5}(?!\d)/g);
  return found ? found[found.length - 1] : null;
}

/**
 * The driver and van to start a trip for one waiting order with: the default
 * crew of the master route that serves the order's pincode. A route whose
 * driver or van is not free is left out (an order for a route already
 * started joins it with "Add to route"). Two routes with different crews
 * are a choice for the admin, so nothing is filled in then.
 */
export function crewForOrder(
  order: { branch_id: string; delivery_address: { address_line: string } },
  masters: readonly MasterRouteResponse[],
  isFree: (crew: { driverId: string; vehicleId: string }) => boolean,
): TripCrew | null {
  const pincode = pincodeOfAddress(order.delivery_address.address_line);
  if (!pincode) return null;
  const crews = new Map<string, TripCrew>();
  for (const master of masters) {
    if (
      !master.is_active ||
      master.branch_id !== order.branch_id ||
      !master.default_driver_id ||
      !master.default_vehicle_id ||
      !(master.covered_pincodes ?? []).includes(pincode)
    ) {
      continue;
    }
    const crew = {
      driverId: master.default_driver_id,
      vehicleId: master.default_vehicle_id,
      routeName: master.name,
    };
    if (isFree(crew)) crews.set(`${crew.driverId}|${crew.vehicleId}`, crew);
  }
  return crews.size === 1 ? [...crews.values()][0] : null;
}
