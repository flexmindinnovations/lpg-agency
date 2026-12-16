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
import {
  DeliveryService,
  errorMessageFor,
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
  /** The day the board shows, if any; the form starts there. */
  readonly defaultDate = input<Date | null>(null);

  readonly started = output<RouteResponse>();
  /** The admin chose a road typed by hand instead of a saved route. */
  readonly oneOff = output<void>();

  protected readonly masterId = signal<string | null>(null);
  protected readonly day = signal<Date>(new Date());
  protected readonly driverId = signal<string | null>(null);
  protected readonly vehicleId = signal<string | null>(null);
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

  protected planOneOff(): void {
    this.visible.set(false);
    this.oneOff.emit();
  }

  protected onMasterChange(masterId: string | null): void {
    this.masterId.set(masterId);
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
    this.masterId.set(masters.length === 1 ? (masters[0]?.id ?? null) : null);
    this.driverId.set(null);
    this.vehicleId.set(null);
    this.day.set(this.defaultDate() ?? new Date());
    this.error.set(null);
    this.saving.set(false);
  }
}
