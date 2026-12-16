import { map } from 'rxjs';
import { StatusChipCell, customerFacts, type ChipSeverity } from '@lpg/shared/ui';
import { errorMessageFor, isAppError } from '@lpg/shared/data-access';
import type { DataGridColumn } from '@lpg/shared/ui/data-grid';
import {
  type CustomerResponse,
  type CustomerService,
  type MasterRouteMemberResponse,
} from '@lpg/shared/data-access';

/** How the customers on a master route read against its road (the server decides which). */
export const RANGE_LABELS: Record<string, string> = {
  inside: 'On the road',
  outside: 'Off the road',
  unchecked: 'Not checked',
};
export const RANGE_SEVERITY: Record<string, ChipSeverity> = {
  inside: 'success',
  outside: 'warn',
  unchecked: 'secondary',
};

/**
 * What to tell the admin when a master route call fails. A route that cannot
 * be found is named by its name, never by the id the server reports.
 */
export function masterRouteError(error: unknown, name: string | null | undefined): string {
  if (isAppError(error) && error.errorCode === 'RESOURCE_NOT_FOUND') {
    return `${name ? `"${name}"` : 'This master route'} could not be found. It may have been removed; the list has been refreshed.`;
  }
  return errorMessageFor(error);
}

/** "12 Market Road, Talegaon, Pune". */
export function memberAddress(member: MasterRouteMemberResponse): string {
  return [member.line_1, member.area, member.city].filter((part) => !!part).join(', ');
}

/** The customer, address and range columns both master route drawers show. */
export function memberColumns(): DataGridColumn<MasterRouteMemberResponse>[] {
  return [
    { field: 'customer_name', header: 'Customer', sortable: true },
    { field: 'line_1', header: 'Address', valueFormatter: (_value, row) => memberAddress(row) },
    { field: 'pincode', header: 'Pincode', sortable: true, width: 110, priority: 'low' },
    {
      field: 'range_status',
      header: 'Road',
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: { labelMap: RANGE_LABELS, severityMap: RANGE_SEVERITY },
    },
    {
      field: 'distance_km',
      header: 'From the road',
      width: 130,
      priority: 'low',
      valueFormatter: (value) => (typeof value === 'number' ? `${value.toFixed(1)} km` : '—'),
    },
  ];
}

/** The customer box: search on the server by name, phone or consumer number. */
export function customerSearchFor(customers: CustomerService) {
  return {
    search: (query: string) =>
      customers.list(0, 20, query || undefined).pipe(map((page) => page.items)),
    itemLabel: (customer: CustomerResponse) => customer.full_name,
    itemDetail: customerFacts,
  };
}
