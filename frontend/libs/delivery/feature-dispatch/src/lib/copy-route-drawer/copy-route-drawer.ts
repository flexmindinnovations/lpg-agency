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
import { HttpErrorResponse } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { ButtonDirective } from 'primeng/button';
import { DatePicker } from 'primeng/datepicker';
import { Drawer } from 'primeng/drawer';
import { Message } from 'primeng/message';
import { Select } from 'primeng/select';
import { DrawerA11yDirective, SectionCardComponent } from '@lpg/shared/ui';
import {
  DeliveryService,
  errorMessageFor,
  toAppError,
  type CopyRouteRequest,
  type RouteResponse,
} from '@lpg/shared/data-access';
import type { CrewOption } from '../new-route-drawer/new-route-drawer';

function dateOnly(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

function tomorrow(): Date {
  const day = new Date();
  day.setDate(day.getDate() + 1);
  return day;
}

/**
 * Repeat a route on another day: the same road, distance from the road,
 * pincodes and cutoff time, with a new number. The driver and van stay the same
 * unless another is chosen, since the same crew often runs the same route.
 */
@Component({
  selector: 'lpg-copy-route-drawer',
  standalone: true,
  imports: [
    FormsModule,
    ButtonDirective,
    DatePicker,
    Drawer,
    DrawerA11yDirective,
    Message,
    Select,
    SectionCardComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './copy-route-drawer.html',
  styleUrl: './copy-route-drawer.css',
})
export class CopyRouteDrawer {
  private readonly delivery = inject(DeliveryService);

  readonly visible = model(false);
  readonly route = input.required<RouteResponse | null>();
  readonly drivers = input.required<CrewOption[]>();
  readonly vehicles = input.required<CrewOption[]>();

  readonly copied = output<RouteResponse>();

  protected readonly day = signal<Date>(tomorrow());
  protected readonly driverId = signal<string | null>(null);
  protected readonly vehicleId = signal<string | null>(null);
  protected readonly saving = signal(false);
  protected readonly error = signal<string | null>(null);

  protected readonly title = computed(() => {
    const number = this.route()?.plan?.number;
    return number ? `Copy ${number}` : 'Copy route';
  });

  constructor() {
    // Every time it opens it starts on tomorrow, with the same crew.
    effect(() => {
      if (!this.visible()) return;
      this.day.set(tomorrow());
      this.driverId.set(null);
      this.vehicleId.set(null);
      this.error.set(null);
      this.saving.set(false);
    });
  }

  protected save(): void {
    const route = this.route();
    if (!route || this.saving()) return;
    const request: CopyRouteRequest = {
      route_date: dateOnly(this.day()),
      driver_id: this.driverId(),
      vehicle_id: this.vehicleId(),
    };
    this.saving.set(true);
    this.error.set(null);
    this.delivery.copyManagedRoute(route.id, request).subscribe({
      next: (copy) => {
        this.saving.set(false);
        this.visible.set(false);
        this.copied.emit(copy);
      },
      error: (error: unknown) => {
        this.saving.set(false);
        this.error.set(
          errorMessageFor(error instanceof HttpErrorResponse ? toAppError(error) : error),
        );
      },
    });
  }
}
