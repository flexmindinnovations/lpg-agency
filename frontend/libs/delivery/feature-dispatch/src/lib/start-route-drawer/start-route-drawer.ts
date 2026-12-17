import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  input,
  LOCALE_ID,
  model,
  output,
  signal,
  untracked,
  viewChild,
  type ElementRef,
} from '@angular/core';
import { DatePipe, formatDate } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { concatMap, from } from 'rxjs';
import { ButtonDirective } from 'primeng/button';
import { DatePicker } from 'primeng/datepicker';
import { Drawer } from 'primeng/drawer';
import { Message } from 'primeng/message';
import { Select } from 'primeng/select';
import { DrawerA11yDirective, FormFieldComponent, SectionCardComponent } from '@lpg/shared/ui';
import { DataGridComponent, rowActionsColumn, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import type { OrderChoice } from '../add-orders-drawer/add-orders-drawer';
import {
  DeliveryService,
  errorMessageFor,
  toAppError,
  type MasterRouteMemberResponse,
  type MasterRouteResponse,
  type RouteResponse,
  type StartMasterRouteRequest,
} from '@lpg/shared/data-access';
import { dayCrew, dateOnly, markBusy, type CrewOption } from '../day-crew';
import { firstPart } from '../place-search';

/** A customer of the chosen route and the orders of theirs that will join its trip. */
interface CustomerOrders {
  readonly addressId: string;
  readonly customer: string;
  readonly address: string;
  readonly orders: OrderChoice[];
}

/** One order of the trip as a table row. */
interface StartOrderRow {
  readonly id: string;
  readonly number: string;
  readonly customer: string;
  readonly address: string;
  readonly cylinders: string;
  readonly day: string;
}

/**
 * Where a trip is created and saved: a master route for a day, or (through
 * `oneOff`) a road typed by hand. The saved trip copies the master route's
 * road; the day's driver and van are chosen here, and each may be on several
 * saved trips as long as they are on different days (DO-23, amended
 * 2026-12-17). Orders close at the agency's usual time. A saved trip is
 * started from the board ("Start trip").
 */
@Component({
  selector: 'lpg-start-route-drawer',
  standalone: true,
  imports: [
    FormsModule,
    DatePipe,
    ButtonDirective,
    DatePicker,
    Drawer,
    DrawerA11yDirective,
    FormFieldComponent,
    Message,
    Select,
    SectionCardComponent,
    DataGridComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './start-route-drawer.html',
  styleUrl: './start-route-drawer.css',
})
export class StartRouteDrawer {
  private readonly delivery = inject(DeliveryService);
  private readonly locale = inject(LOCALE_ID);
  private readonly fields = viewChild<ElementRef<HTMLElement>>('fields');

  readonly visible = model(false);
  /** The master routes that can be started (switched on). */
  readonly masters = input.required<MasterRouteResponse[]>();
  readonly drivers = input.required<CrewOption[]>();
  readonly vehicles = input.required<CrewOption[]>();
  /** Confirmed orders waiting for a route; the ones from this route's customers are listed. */
  readonly orders = input<OrderChoice[]>([]);
  /** The day the board shows, if any; the form starts there. */
  readonly defaultDate = input<Date | null>(null);

  /** A trip was saved (the drawer may stay open to save another). */
  readonly saved = output<RouteResponse>();
  /** The admin clicked an order number to see it; the page shows it in the order dialog. */
  readonly orderOpened = output<string>();
  /** Orders the admin added by hand that the trip could not take; the page says so. */
  readonly extraOrdersMissed = output<string>();
  /** The admin chose a road typed by hand instead of a saved route. */
  readonly oneOff = output<void>();

  protected readonly masterId = signal<string | null>(null);
  protected readonly day = signal<Date>(new Date());
  protected readonly driverId = signal<string | null>(null);
  protected readonly vehicleId = signal<string | null>(null);
  /** The chosen route's customers; null until they have loaded. */
  protected readonly members = signal<MasterRouteMemberResponse[] | null>(null);
  protected readonly membersError = signal<string | null>(null);
  /** Orders added by hand, in the order they were picked. */
  private readonly extraIds = signal<string[]>([]);
  protected readonly saving = signal(false);
  protected readonly error = signal<string | null>(null);
  /** Said after a trip is saved and the drawer stays open for the next one. */
  protected readonly savedNote = signal<string | null>(null);
  /** The open trips on the chosen day, from the server; their crews are busy that day. */
  private readonly crew = dayCrew(this.visible, this.day);

  /** The order number opens the order, as it does on every other table. */
  private readonly orderColumn: DataGridColumn<StartOrderRow> = {
    field: 'number',
    header: 'Order',
    sortable: true,
    width: 150,
    onLinkClick: (row) => this.orderOpened.emit(row.id),
  };
  protected readonly routeOrderColumns: DataGridColumn<StartOrderRow>[] = [
    this.orderColumn,
    { field: 'customer', header: 'Customer', sortable: true },
    { field: 'address', header: 'Address', priority: 'low' },
    { field: 'cylinders', header: 'Cylinders', width: 140 },
  ];
  protected readonly extraOrderColumns: DataGridColumn<StartOrderRow>[] = [
    this.orderColumn,
    { field: 'customer', header: 'Customer', sortable: true },
    { field: 'cylinders', header: 'Cylinders', width: 140 },
    { field: 'day', header: 'Day', width: 130, priority: 'low' },
    rowActionsColumn<StartOrderRow>([
      {
        icon: 'pi pi-times',
        text: 'Remove',
        label: (row) => `Remove order ${row.number} from this trip`,
        severity: 'danger',
        onAction: (row) => this.removeExtra(row.id),
      },
    ]),
  ];

  protected readonly master = computed(
    () => this.masters().find((m) => m.id === this.masterId()) ?? null,
  );
  protected readonly masterChoices = computed(() =>
    this.masters().map((m) => ({
      id: m.id,
      label: `${m.name} · ${firstPart(m.start.label || 'start')} to ${firstPart(m.end.label || 'end')}`,
    })),
  );
  protected readonly driverChoices = computed(() =>
    markBusy(this.drivers(), this.crew.busy().drivers),
  );
  protected readonly vehicleChoices = computed(() =>
    markBusy(this.vehicles(), this.crew.busy().vehicles),
  );
  /** The route's customers who have an order waiting for the chosen day, with those orders. */
  protected readonly customersWithOrders = computed<CustomerOrders[]>(() => {
    const members = this.members() ?? [];
    const day = dateOnly(this.day());
    const waiting = this.orders().filter((o) => dateOnly(new Date(o.requestedDate)) === day);
    return members
      .map((member) => ({
        addressId: member.address_id,
        customer: member.customer_name,
        address: [member.line_1, member.area, member.city].filter(Boolean).join(', '),
        orders: waiting.filter((o) => o.addressId === member.address_id),
      }))
      .filter((row) => row.orders.length > 0);
  });
  /** Waiting orders that will not join by themselves and have not been picked yet. */
  protected readonly extraChoices = computed(() => {
    const listed = new Set(
      this.customersWithOrders().flatMap((row) => row.orders.map((o) => o.id)),
    );
    const picked = new Set(this.extraIds());
    return this.orders()
      .filter((o) => !listed.has(o.id) && !picked.has(o.id))
      .map((o) => ({
        id: o.id,
        label: [o.number, o.customer, o.cylinders, o.day].filter(Boolean).join(' · '),
      }));
  });
  protected readonly extraOrders = computed(() => {
    const byId = new Map(this.orders().map((o) => [o.id, o]));
    return this.extraIds().flatMap((id) => byId.get(id) ?? []);
  });
  /** The route's own orders for the day, one table row each. */
  protected readonly routeOrderRows = computed<StartOrderRow[]>(() =>
    this.customersWithOrders().flatMap((row) =>
      row.orders.map((o) => ({
        id: o.id,
        number: o.number,
        customer: row.customer,
        address: row.address,
        cylinders: o.cylinders,
        day: o.day,
      })),
    ),
  );
  protected readonly orderCount = computed(() =>
    this.customersWithOrders().reduce((sum, row) => sum + row.orders.length, 0),
  );
  protected readonly canSave = computed(
    () =>
      !this.saving() &&
      this.master() !== null &&
      this.driverId() !== null &&
      this.vehicleId() !== null,
  );

  constructor() {
    // Every time the drawer opens it starts clean, on the chosen master route.
    effect(() => {
      if (!this.visible()) return;
      this.reset();
    });
    // A driver or van picked earlier may be busy on the day just chosen.
    effect(() => {
      const busy = this.crew.busy();
      untracked(() => {
        const driver = this.driverId();
        if (driver !== null && busy.drivers.has(driver)) this.driverId.set(null);
        const vehicle = this.vehicleId();
        if (vehicle !== null && busy.vehicles.has(vehicle)) this.vehicleId.set(null);
      });
    });
  }

  protected addExtra(orderId: string | null): void {
    if (orderId === null || this.extraIds().includes(orderId)) return;
    this.extraIds.set([...this.extraIds(), orderId]);
  }

  protected removeExtra(orderId: string): void {
    this.extraIds.set(this.extraIds().filter((id) => id !== orderId));
  }

  protected planOneOff(): void {
    this.visible.set(false);
    this.oneOff.emit();
  }

  protected onMasterChange(masterId: string | null): void {
    this.masterId.set(masterId);
    this.loadMembers(masterId);
  }

  private loadMembers(masterId: string | null): void {
    this.members.set(null);
    this.membersError.set(null);
    if (masterId === null) return;
    this.delivery.getMasterRoute(masterId).subscribe({
      // A reply for a route the admin has since left is not this form's.
      next: (detail) => this.masterId() === masterId && this.members.set(detail.members),
      error: (error: unknown) =>
        this.masterId() === masterId && this.membersError.set(errorMessageFor(error)),
    });
  }

  protected save(addAnother = false): void {
    const master = this.master();
    const driverId = this.driverId();
    const vehicleId = this.vehicleId();
    if (!this.canSave() || master === null || !driverId || !vehicleId) return;

    const request: StartMasterRouteRequest = {
      route_date: dateOnly(this.day()),
      driver_id: driverId,
      vehicle_id: vehicleId,
    };
    this.saving.set(true);
    this.error.set(null);
    this.delivery.startMasterRoute(master.id, request).subscribe({
      next: (route) => this.addExtraOrders(route, addAnother),
      error: (error: unknown) => {
        this.saving.set(false);
        this.error.set(errorMessageFor(error));
      },
    });
  }

  /**
   * The trip exists now; put the orders picked by hand on it, one at a time
   * (each is its own transaction on the server, as in the Add orders drawer).
   * The first one the server refuses stops the rest, and the trip stays.
   */
  private addExtraOrders(route: RouteResponse, addAnother: boolean): void {
    const ids = this.extraIds();
    const finish = (missed: string | null): void => {
      this.saving.set(false);
      this.saved.emit(route);
      if (missed !== null) this.extraOrdersMissed.emit(missed);
      if (addAnother) this.readyForAnother(route);
      else this.visible.set(false);
    };
    if (ids.length === 0) {
      finish(null);
      return;
    }
    let done = 0;
    from(ids)
      .pipe(concatMap((orderId) => this.delivery.assignOrderToRoute(route.id, orderId)))
      .subscribe({
        next: () => (done += 1),
        complete: () => finish(null),
        error: (error: unknown) => {
          const reason = errorMessageFor(
            error instanceof HttpErrorResponse ? toAppError(error) : error,
          );
          finish(
            `The trip is started, but only ${done} of the ${ids.length} orders you added went on it: ${reason}`,
          );
        },
      });
  }

  /** The trip is saved; keep the route and day, clear what belongs to one trip. */
  private readyForAnother(route: RouteResponse): void {
    this.extraIds.set([]);
    this.driverId.set(null);
    this.vehicleId.set(null);
    this.crew.refresh();
    // The confirmation is at the top of the form; the admin pressed a button at the bottom.
    const fields = this.fields();
    if (fields) fields.nativeElement.scrollTop = 0;
    this.savedNote.set(
      `Route ${route.plan?.number ?? ''} is saved for ${formatDate(this.day(), 'mediumDate', this.locale)}. Pick the next driver and van to save another.`.replace(
        '  ',
        ' ',
      ),
    );
  }

  private reset(): void {
    const masters = this.masters();
    this.onMasterChange(masters.length === 1 ? (masters[0]?.id ?? null) : null);
    this.extraIds.set([]);
    this.driverId.set(null);
    this.vehicleId.set(null);
    this.day.set(this.defaultDate() ?? new Date());
    this.error.set(null);
    this.savedNote.set(null);
    this.saving.set(false);
  }
}
