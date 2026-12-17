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
import { FormsModule } from '@angular/forms';
import { DatePipe } from '@angular/common';
import { ButtonDirective } from 'primeng/button';
import { DatePicker } from 'primeng/datepicker';
import { Drawer } from 'primeng/drawer';
import { InputNumber } from 'primeng/inputnumber';
import { InputText } from 'primeng/inputtext';
import { Message } from 'primeng/message';
import { Select } from 'primeng/select';
import {
  DrawerA11yDirective,
  FormFieldComponent,
  SearchSelect,
  SectionCardComponent,
} from '@lpg/shared/ui';
import {
  DeliveryService,
  errorMessageFor,
  type BranchResponse,
  type CreateRouteRequest,
  type RouteResponse,
} from '@lpg/shared/data-access';
import {
  EMPTY_TYPED_PLACE,
  geoPointOf,
  MIN_SEARCH_LENGTH,
  placeSearchFor,
  typedPoint,
  type PlaceChoice,
  type TypedPlace,
} from '../place-search';
import { dateOnly, dayCrew, markBusy, type CrewOption } from '../day-crew';

/** India time, where every agency's day starts and ends. */
const INDIA_OFFSET = '+05:30';
const DEFAULT_CORRIDOR_KM = 3;
const MAX_CORRIDOR_KM = 25;
const PINCODE = /^[1-9][0-9]{5}$/;

/** The pincodes in what staff typed: six digits each, split on commas or spaces. */
export function parsePincodes(text: string): { valid: string[]; invalid: string[] } {
  const parts = text
    .split(/[\s,;]+/)
    .map((part) => part.trim())
    .filter((part) => part !== '');
  const unique = [...new Set(parts)];
  return {
    valid: unique.filter((part) => PINCODE.test(part)),
    invalid: unique.filter((part) => !PINCODE.test(part)),
  };
}

/** The cutoff as an instant: the route's day at that time, India time. */
export function cutoffInstant(day: Date, time: Date | null): string | null {
  if (time === null) return null;
  const hours = String(time.getHours()).padStart(2, '0');
  const minutes = String(time.getMinutes()).padStart(2, '0');
  return `${dateOnly(day)}T${hours}:${minutes}:00${INDIA_OFFSET}`;
}

/**
 * Plan a route: where it starts and ends, who drives what, and how far from
 * the road an order may be and still join. Orders on the road are put on it by
 * themselves; staff only plan the day.
 */
@Component({
  selector: 'lpg-new-route-drawer',
  standalone: true,
  imports: [
    FormsModule,
    DatePipe,
    ButtonDirective,
    DatePicker,
    Drawer,
    DrawerA11yDirective,
    FormFieldComponent,
    InputNumber,
    InputText,
    Message,
    Select,
    SearchSelect,
    SectionCardComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './new-route-drawer.html',
  styleUrl: './new-route-drawer.css',
})
export class NewRouteDrawer {
  private readonly delivery = inject(DeliveryService);

  readonly visible = model(false);
  readonly branches = input.required<BranchResponse[]>();
  readonly drivers = input.required<CrewOption[]>();
  readonly vehicles = input.required<CrewOption[]>();
  /** The branch the board is filtered to, if any; the form starts there. */
  readonly defaultBranchId = input<string | null>(null);
  /** The day the board shows, if any; the form starts there. */
  readonly defaultDate = input<Date | null>(null);

  readonly created = output<RouteResponse>();

  protected readonly branchId = signal<string | null>(null);
  protected readonly day = signal<Date>(new Date());
  protected readonly driverId = signal<string | null>(null);
  protected readonly vehicleId = signal<string | null>(null);
  /** Who has an open trip on the chosen day; a saved trip for another day does not block a crew. */
  private readonly crew = dayCrew(this.visible, this.day);
  protected readonly driverChoices = computed(() =>
    markBusy(this.drivers(), this.crew.busy().drivers),
  );
  protected readonly vehicleChoices = computed(() =>
    markBusy(this.vehicles(), this.crew.busy().vehicles),
  );
  protected readonly start = signal<PlaceChoice | null>(null);
  protected readonly end = signal<PlaceChoice | null>(null);
  protected readonly corridorKm = signal<number>(DEFAULT_CORRIDOR_KM);
  protected readonly cutoffTime = signal<Date | null>(null);
  protected readonly pincodeText = signal('');

  /** Staff type the places in when the map service can't be asked. */
  protected readonly byHand = signal(false);
  protected readonly searchNote = signal<string | null>(null);
  protected readonly manualStart = signal<TypedPlace>(EMPTY_TYPED_PLACE);
  protected readonly manualEnd = signal<TypedPlace>(EMPTY_TYPED_PLACE);

  protected readonly saving = signal(false);
  protected readonly error = signal<string | null>(null);

  protected readonly maxCorridorKm = MAX_CORRIDOR_KM;
  protected readonly minSearchLength = MIN_SEARCH_LENGTH;
  protected readonly attribution = signal('Search by LocationIQ.com');

  protected readonly pincodes = computed(() => parsePincodes(this.pincodeText()));
  protected readonly singleBranch = computed(() => this.branches().length === 1);

  protected readonly startPoint = computed(() =>
    !this.byHand() && this.start() !== null
      ? geoPointOf(this.start() as PlaceChoice)
      : typedPoint(this.manualStart()),
  );
  protected readonly endPoint = computed(() =>
    !this.byHand() && this.end() !== null
      ? geoPointOf(this.end() as PlaceChoice)
      : typedPoint(this.manualEnd()),
  );

  protected readonly canSave = computed(
    () =>
      !this.saving() &&
      this.branchId() !== null &&
      this.driverId() !== null &&
      this.vehicleId() !== null &&
      this.startPoint() !== null &&
      this.endPoint() !== null &&
      this.corridorKm() > 0 &&
      this.corridorKm() <= MAX_CORRIDOR_KM &&
      this.pincodes().invalid.length === 0,
  );

  constructor() {
    // Every time the drawer opens it starts clean, on the board's branch and day.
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

  /** The search the two place boxes share; shorter than three letters asks nothing. */
  protected readonly search = placeSearchFor(this.delivery, {
    onAttribution: (text) => this.attribution.set(text),
    onWorking: () => this.searchNote.set(null),
    onBlocked: (note) => {
      this.byHand.set(true);
      this.searchNote.set(note);
    },
  });

  protected readonly placeLabel = (place: PlaceChoice): string => place.label;
  protected readonly placeDetail = (place: PlaceChoice): string => place.pincode ?? '';

  protected onBranchChange(branchId: string | null): void {
    this.branchId.set(branchId);
  }

  protected onDayChange(day: Date | null): void {
    if (day !== null) this.day.set(day);
  }

  protected onManualChange(
    which: 'start' | 'end',
    field: keyof TypedPlace,
    value: string | number | null,
  ): void {
    const target = which === 'start' ? this.manualStart : this.manualEnd;
    target.update((current) => ({ ...current, [field]: value }));
  }

  protected save(): void {
    const start = this.startPoint();
    const end = this.endPoint();
    const branchId = this.branchId();
    const driverId = this.driverId();
    const vehicleId = this.vehicleId();
    if (!this.canSave() || !start || !end || !branchId || !driverId || !vehicleId) return;

    const request: CreateRouteRequest = {
      branch_id: branchId,
      driver_id: driverId,
      vehicle_id: vehicleId,
      route_date: dateOnly(this.day()),
      start,
      end,
      corridor_km: this.corridorKm(),
      covered_pincodes: this.pincodes().valid,
      cutoff_at: cutoffInstant(this.day(), this.cutoffTime()),
    };
    this.saving.set(true);
    this.error.set(null);
    this.delivery.createManagedRoute(request).subscribe({
      next: (route) => {
        this.saving.set(false);
        this.visible.set(false);
        this.created.emit(route);
      },
      error: (error: unknown) => {
        this.saving.set(false);
        this.error.set(errorMessageFor(error));
      },
    });
  }

  private reset(): void {
    const branches = this.branches();
    this.branchId.set(
      this.defaultBranchId() ?? (branches.length === 1 ? (branches[0]?.id ?? null) : null),
    );
    this.day.set(this.defaultDate() ?? new Date());
    this.driverId.set(null);
    this.vehicleId.set(null);
    this.start.set(null);
    this.end.set(null);
    this.corridorKm.set(DEFAULT_CORRIDOR_KM);
    this.cutoffTime.set(null);
    this.pincodeText.set('');
    this.byHand.set(false);
    this.searchNote.set(null);
    this.manualStart.set(EMPTY_TYPED_PLACE);
    this.manualEnd.set(EMPTY_TYPED_PLACE);
    this.error.set(null);
    this.saving.set(false);
  }
}
