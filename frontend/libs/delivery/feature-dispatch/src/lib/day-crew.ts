import { computed, effect, inject, signal, type Signal } from '@angular/core';
import { DeliveryService, type RouteResponse } from '@lpg/shared/data-access';

/** A driver or van the office can pick; `disabled` when already on a trip that day. */
export interface CrewOption {
  readonly id: string;
  readonly label: string;
  readonly disabled: boolean;
}

export interface BusyCrew {
  readonly drivers: ReadonlySet<string>;
  readonly vehicles: ReadonlySet<string>;
}

const OPEN_TRIP_STATUSES: ReadonlySet<string> = new Set(['planned', 'loaded', 'in_progress']);

export function dateOnly(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

/**
 * Who has an open trip on a day (DO-23 is per day: a saved trip for another
 * day does not block a crew). While the drawer is open it asks the server for
 * the chosen day's trips, again whenever the day changes or `refresh()` is
 * called. Call it where a component is built (it needs the injection context).
 */
export function dayCrew(visible: Signal<boolean>, day: Signal<Date>) {
  const delivery = inject(DeliveryService);
  const trips = signal<RouteResponse[]>([]);
  const tick = signal(0);

  effect(() => {
    const asked = dateOnly(day());
    tick();
    if (!visible()) return;
    delivery.listRoutes(1, 100, undefined, undefined, asked, asked).subscribe({
      next: (page) => dateOnly(day()) === asked && trips.set(page.items),
      // The server still refuses a busy crew; without the list nobody is greyed out.
      error: () => dateOnly(day()) === asked && trips.set([]),
    });
  });

  const busy = computed<BusyCrew>(() => {
    const drivers = new Set<string>();
    const vehicles = new Set<string>();
    for (const trip of trips()) {
      if (!OPEN_TRIP_STATUSES.has(trip.status)) continue;
      drivers.add(trip.driver_id);
      vehicles.add(trip.vehicle_id);
    }
    return { drivers, vehicles };
  });

  return { busy, refresh: () => tick.update((n) => n + 1) };
}

/** The same options, those in `busy` greyed out and labelled. */
export function markBusy(options: readonly CrewOption[], busy: ReadonlySet<string>): CrewOption[] {
  return options.map((option) =>
    busy.has(option.id)
      ? { ...option, label: `${option.label} (on a trip that day)`, disabled: true }
      : option,
  );
}
