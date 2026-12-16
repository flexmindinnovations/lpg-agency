import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  input,
  model,
  output,
  signal,
} from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ButtonDirective } from 'primeng/button';
import { DatePicker } from 'primeng/datepicker';
import { Drawer } from 'primeng/drawer';
import { Message } from 'primeng/message';
import { Select } from 'primeng/select';
import { DrawerA11yDirective, FormFieldComponent, SectionCardComponent } from '@lpg/shared/ui';
import type { OrderChoice } from '../add-orders-drawer/add-orders-drawer';
import {
  DeliveryService,
  errorMessageFor,
  type MasterRouteMemberResponse,
  type MasterRouteResponse,
  type RouteResponse,
  type StartMasterRouteRequest,
} from '@lpg/shared/data-access';
import { firstPart } from '../place-search';

/** A driver or van the office can pick; `disabled` when already on a trip. */
export interface StartCrewOption {
  readonly id: string;
  readonly label: string;
  readonly disabled: boolean;
}

/** A customer of the chosen route and the orders of theirs that will join its trip. */
interface CustomerOrders {
  readonly addressId: string;
  readonly customer: string;
  readonly address: string;
  readonly orders: OrderChoice[];
}

function dateOnly(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

/**
 * The one place to start a trip: a saved master route for a day, or (through
 * `oneOff`) a road typed by hand. The admin's daily step: start a master route for a day. The trip copies the
 * master route's road; the day's driver and van are chosen here. Orders close
 * at the agency's usual time.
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
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './start-route-drawer.html',
  styleUrl: './start-route-drawer.css',
})
export class StartRouteDrawer {
  private readonly delivery = inject(DeliveryService);

  readonly visible = model(false);
  /** The master routes that can be started (switched on). */
  readonly masters = input.required<MasterRouteResponse[]>();
  readonly drivers = input.required<StartCrewOption[]>();
  readonly vehicles = input.required<StartCrewOption[]>();
  /** Confirmed orders waiting for a route; the ones from this route's customers are listed. */
  readonly orders = input<OrderChoice[]>([]);
  /** The day the board shows, if any; the form starts there. */
  readonly defaultDate = input<Date | null>(null);

  readonly started = output<RouteResponse>();
  /** The admin clicked an order number to see it; the page shows it in the order dialog. */
  readonly orderOpened = output<string>();
  /** The admin chose a road typed by hand instead of a saved route. */
  readonly oneOff = output<void>();

  protected readonly masterId = signal<string | null>(null);
  protected readonly day = signal<Date>(new Date());
  protected readonly driverId = signal<string | null>(null);
  protected readonly vehicleId = signal<string | null>(null);
  /** The chosen route's customers; null until they have loaded. */
  protected readonly members = signal<MasterRouteMemberResponse[] | null>(null);
  protected readonly membersError = signal<string | null>(null);
  /** Customers whose orders are folded away; everyone starts open. */
  private readonly collapsed = signal<ReadonlySet<string>>(new Set());
  protected readonly saving = signal(false);
  protected readonly error = signal<string | null>(null);

  protected readonly master = computed(
    () => this.masters().find((m) => m.id === this.masterId()) ?? null,
  );
  protected readonly masterChoices = computed(() =>
    this.masters().map((m) => ({
      id: m.id,
      label: `${m.name} · ${firstPart(m.start.label || 'start')} to ${firstPart(m.end.label || 'end')}`,
    })),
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
  }

  protected isCollapsed(addressId: string): boolean {
    return this.collapsed().has(addressId);
  }

  protected toggle(addressId: string): void {
    const next = new Set(this.collapsed());
    if (!next.delete(addressId)) next.add(addressId);
    this.collapsed.set(next);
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
    this.collapsed.set(new Set());
    if (masterId === null) return;
    this.delivery.getMasterRoute(masterId).subscribe({
      // A reply for a route the admin has since left is not this form's.
      next: (detail) => this.masterId() === masterId && this.members.set(detail.members),
      error: (error: unknown) =>
        this.masterId() === masterId && this.membersError.set(errorMessageFor(error)),
    });
  }

  protected save(): void {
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
      next: (route) => {
        this.saving.set(false);
        this.visible.set(false);
        this.started.emit(route);
      },
      error: (error: unknown) => {
        this.saving.set(false);
        this.error.set(errorMessageFor(error));
      },
    });
  }

  private reset(): void {
    const masters = this.masters();
    this.onMasterChange(masters.length === 1 ? (masters[0]?.id ?? null) : null);
    this.driverId.set(null);
    this.vehicleId.set(null);
    this.day.set(this.defaultDate() ?? new Date());
    this.error.set(null);
    this.saving.set(false);
  }
}
