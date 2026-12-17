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
import { dateOnly, dayCrew, markBusy, type CrewOption } from '../day-crew';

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

  /** Who has an open trip on the chosen day; a saved trip for another day does not block a crew. */
  private readonly crew = dayCrew(this.visible, this.day);
  protected readonly driverChoices = computed(() =>
    markBusy(this.drivers(), this.crew.busy().drivers),
  );
  protected readonly vehicleChoices = computed(() =>
    markBusy(this.vehicles(), this.crew.busy().vehicles),
  );
  /** Left as "Same driver" / "Same vehicle", the copy keeps the original's, who may be busy that day. */
  protected readonly sameCrewNote = computed(() => {
    const route = this.route();
    if (!route) return null;
    const busy = this.crew.busy();
    const driver = this.driverId() === null && busy.drivers.has(route.driver_id);
    const vehicle = this.vehicleId() === null && busy.vehicles.has(route.vehicle_id);
    if (driver && vehicle)
      return 'The same driver and van already have a trip that day. Choose others.';
    if (driver) return 'The same driver already has a trip that day. Choose another driver.';
    if (vehicle) return 'The same van already has a trip that day. Choose another van.';
    return null;
  });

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

  protected save(): void {
    const route = this.route();
    if (!route || this.saving() || this.sameCrewNote() !== null) return;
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
