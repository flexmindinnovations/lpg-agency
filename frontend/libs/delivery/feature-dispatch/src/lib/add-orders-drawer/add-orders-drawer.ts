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
  untracked,
} from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { concatMap, from, map } from 'rxjs';
import { ButtonDirective } from 'primeng/button';
import { Checkbox } from 'primeng/checkbox';
import { Drawer } from 'primeng/drawer';
import { Message } from 'primeng/message';
import { Select } from 'primeng/select';
import { DrawerA11yDirective, SectionCardComponent } from '@lpg/shared/ui';
import { DeliveryService, errorMessageFor, toAppError } from '@lpg/shared/data-access';

/** A route an order can be added to: planned, so the van is not loaded yet. */
export interface RouteChoice {
  readonly id: string;
  readonly label: string;
  readonly branchId: string;
}

/** A confirmed order that is not on any route yet. */
export interface OrderChoice {
  readonly id: string;
  readonly branchId: string;
  /** The delivery address, which says which master route's customer it is. */
  readonly addressId: string;
  readonly number: string;
  readonly customer: string;
  readonly address: string;
  readonly cylinders: string;
  readonly day: string;
  /** The day the customer asked for, as the order carries it (a date or a timestamp). */
  readonly requestedDate: string;
}

/**
 * Puts orders that are waiting for a route onto a planned one by hand, without
 * loading or sending the van. It opens from a trip (the route is chosen) or
 * from an Unrouted card (the order is chosen); either way the admin can change
 * both. Only orders of the route's own branch are listed, as the automatic
 * matching does.
 */
@Component({
  selector: 'lpg-add-orders-drawer',
  standalone: true,
  imports: [
    FormsModule,
    ButtonDirective,
    Checkbox,
    Drawer,
    DrawerA11yDirective,
    Message,
    Select,
    SectionCardComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './add-orders-drawer.html',
  styleUrl: './add-orders-drawer.css',
})
export class AddOrdersDrawer {
  private readonly delivery = inject(DeliveryService);

  readonly visible = model(false);
  readonly routes = input.required<RouteChoice[]>();
  readonly orders = input.required<OrderChoice[]>();
  /** The route to start on (opened from a trip). */
  readonly presetRouteId = input<string | null>(null);
  /** The order to tick to start with (opened from an Unrouted card). */
  readonly presetOrderId = input<string | null>(null);

  /** How many orders were put on the route; the page reloads its lists. */
  readonly added = output<number>();

  protected readonly routeId = signal<string | null>(null);
  private readonly picked = signal<ReadonlySet<string>>(new Set());
  protected readonly saving = signal(false);
  protected readonly error = signal<string | null>(null);

  /** Opened for one order, only routes of its branch make sense. */
  protected readonly routeChoices = computed(() => {
    const order = this.orders().find((o) => o.id === this.presetOrderId());
    return order ? this.routes().filter((r) => r.branchId === order.branchId) : this.routes();
  });

  protected readonly candidates = computed(() => {
    const route = this.routes().find((r) => r.id === this.routeId());
    return route ? this.orders().filter((o) => o.branchId === route.branchId) : [];
  });

  /** Ticked orders that are still waiting (one just added drops out of the list). */
  private readonly pickedIds = computed(() =>
    this.candidates()
      .filter((o) => this.picked().has(o.id))
      .map((o) => o.id),
  );
  protected readonly pickedCount = computed(() => this.pickedIds().length);
  protected readonly allPicked = computed(
    () => this.candidates().length > 0 && this.pickedCount() === this.candidates().length,
  );

  protected readonly emptyHint = computed(() =>
    this.routeId()
      ? 'No confirmed orders for this route’s branch are waiting for a route.'
      : 'Choose a route to see the orders that can join it.',
  );

  constructor() {
    // Every time it opens it starts from what it was opened for.
    effect(() => {
      if (!this.visible()) return;
      untracked(() => {
        const orderId = this.presetOrderId();
        const choices = this.routeChoices();
        this.routeId.set(
          this.presetRouteId() ?? (orderId && choices.length === 1 ? choices[0].id : null),
        );
        this.picked.set(new Set(orderId ? [orderId] : []));
        this.error.set(null);
        this.saving.set(false);
      });
    });
  }

  protected isPicked(orderId: string): boolean {
    return this.picked().has(orderId);
  }

  protected toggle(orderId: string, checked: boolean): void {
    const next = new Set(this.picked());
    if (checked) next.add(orderId);
    else next.delete(orderId);
    this.picked.set(next);
  }

  protected toggleAll(checked: boolean): void {
    this.picked.set(new Set(checked ? this.candidates().map((o) => o.id) : []));
  }

  protected save(): void {
    const routeId = this.routeId();
    const ids = this.pickedIds();
    if (!routeId || ids.length === 0 || this.saving()) return;
    this.saving.set(true);
    this.error.set(null);
    let done = 0;
    // One order at a time: each is its own transaction on the server, and the
    // first one the server refuses stops the rest, with the earlier ones kept.
    from(ids)
      .pipe(
        concatMap((orderId) => this.delivery.assignOrderToRoute(routeId, orderId)),
        map(() => (done += 1)),
      )
      .subscribe({
        complete: () => {
          this.saving.set(false);
          this.visible.set(false);
          this.added.emit(done);
        },
        error: (error: unknown) => {
          this.saving.set(false);
          const reason = errorMessageFor(
            error instanceof HttpErrorResponse ? toAppError(error) : error,
          );
          this.error.set(done > 0 ? `${done} added, then it stopped: ${reason}` : reason);
          if (done > 0) this.added.emit(done);
        },
      });
  }
}
