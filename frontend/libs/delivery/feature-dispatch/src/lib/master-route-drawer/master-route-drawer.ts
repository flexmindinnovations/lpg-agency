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
import { FormsModule } from '@angular/forms';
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
  type MasterRouteRequest,
  type MasterRouteResponse,
} from '@lpg/shared/data-access';
import { parsePincodes } from '../new-route-drawer/new-route-drawer';
import {
  EMPTY_TYPED_PLACE,
  MIN_SEARCH_LENGTH,
  geoPointOf,
  placeChoiceOf,
  placeSearchFor,
  typedPoint,
  type PlaceChoice,
  type TypedPlace,
} from '../place-search';

/** A driver or van the office can pick. */
export interface CrewChoice {
  readonly id: string;
  readonly label: string;
}

const DEFAULT_CORRIDOR_KM = 3;
const MAX_CORRIDOR_KM = 25;
const MAX_NAME_LENGTH = 120;

/** "HH:MM:SS" from the server as a clock time on today's date, for the time picker. */
export function timeOfDay(value: string | null | undefined): Date | null {
  if (!value) return null;
  const [hours, minutes] = value.split(':').map(Number);
  if (hours === undefined || minutes === undefined || Number.isNaN(hours + minutes)) return null;
  const date = new Date();
  date.setHours(hours, minutes, 0, 0);
  return date;
}

/** The picker's clock time as "HH:MM:00", the shape the server takes. */
export function timeOfDayText(time: Date | null): string | null {
  if (time === null) return null;
  const hours = String(time.getHours()).padStart(2, '0');
  const minutes = String(time.getMinutes()).padStart(2, '0');
  return `${hours}:${minutes}:00`;
}

/**
 * Keep a master route: the road an agency drives again and again, how far from
 * it an order may be and still join, the pincodes it also covers, when it stops
 * taking orders, and the driver and van it usually has. The day's trip is made
 * from it later ("Start a route"), with the day's crew.
 */
@Component({
  selector: 'lpg-master-route-drawer',
  standalone: true,
  imports: [
    FormsModule,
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
  templateUrl: './master-route-drawer.html',
  styleUrl: './master-route-drawer.css',
})
export class MasterRouteDrawer {
  private readonly delivery = inject(DeliveryService);

  readonly visible = model(false);
  readonly branches = input.required<BranchResponse[]>();
  readonly drivers = input.required<CrewChoice[]>();
  readonly vehicles = input.required<CrewChoice[]>();
  /** The master route being changed; null starts a new one. */
  readonly master = input<MasterRouteResponse | null>(null);
  /** The branch the page is filtered to, if any; a new master route starts there. */
  readonly defaultBranchId = input<string | null>(null);

  readonly saved = output<MasterRouteResponse>();

  protected readonly name = signal('');
  protected readonly branchId = signal<string | null>(null);
  protected readonly start = signal<PlaceChoice | null>(null);
  protected readonly end = signal<PlaceChoice | null>(null);
  protected readonly corridorKm = signal<number>(DEFAULT_CORRIDOR_KM);
  protected readonly cutoffTime = signal<Date | null>(null);
  protected readonly pincodeText = signal('');
  protected readonly driverId = signal<string | null>(null);
  protected readonly vehicleId = signal<string | null>(null);

  protected readonly byHand = signal(false);
  protected readonly searchNote = signal<string | null>(null);
  protected readonly manualStart = signal<TypedPlace>(EMPTY_TYPED_PLACE);
  protected readonly manualEnd = signal<TypedPlace>(EMPTY_TYPED_PLACE);

  protected readonly saving = signal(false);
  protected readonly error = signal<string | null>(null);

  protected readonly maxCorridorKm = MAX_CORRIDOR_KM;
  protected readonly maxNameLength = MAX_NAME_LENGTH;
  protected readonly attribution = signal('Search by LocationIQ.com');

  protected readonly editing = computed(() => this.master() !== null);
  protected readonly title = computed(() =>
    this.editing() ? 'Edit master route' : 'New master route',
  );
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
      this.name().trim() !== '' &&
      this.branchId() !== null &&
      this.startPoint() !== null &&
      this.endPoint() !== null &&
      this.corridorKm() > 0 &&
      this.corridorKm() <= MAX_CORRIDOR_KM &&
      this.pincodes().invalid.length === 0,
  );

  constructor() {
    // Every time the drawer opens it starts clean, or from the master route being changed.
    effect(() => {
      if (!this.visible()) return;
      this.reset();
    });
  }

  protected readonly search = placeSearchFor(this.delivery, {
    onAttribution: (text) => this.attribution.set(text),
    onWorking: () => this.searchNote.set(null),
    onBlocked: (note) => {
      this.byHand.set(true);
      this.searchNote.set(note);
    },
  });

  protected readonly minSearchLength = MIN_SEARCH_LENGTH;
  protected readonly placeLabel = (place: PlaceChoice): string => place.label;
  protected readonly placeDetail = (place: PlaceChoice): string => place.pincode ?? '';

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
    if (!this.canSave() || !start || !end || !branchId) return;

    const request: MasterRouteRequest = {
      branch_id: branchId,
      name: this.name().trim(),
      start,
      end,
      via_points: this.master()?.via_points ?? [],
      corridor_km: this.corridorKm(),
      covered_pincodes: this.pincodes().valid,
      cutoff_time: timeOfDayText(this.cutoffTime()),
      default_driver_id: this.driverId(),
      default_vehicle_id: this.vehicleId(),
    };
    const existing = this.master();
    const call = existing
      ? this.delivery.updateMasterRoute(existing.id, request)
      : this.delivery.createMasterRoute(request);
    this.saving.set(true);
    this.error.set(null);
    call.subscribe({
      next: (saved) => {
        this.saving.set(false);
        this.visible.set(false);
        this.saved.emit(saved);
      },
      error: (error: unknown) => {
        this.saving.set(false);
        this.error.set(errorMessageFor(error));
      },
    });
  }

  private reset(): void {
    const master = this.master();
    const branches = this.branches();
    this.name.set(master?.name ?? '');
    this.branchId.set(
      master?.branch_id ??
        this.defaultBranchId() ??
        (branches.length === 1 ? (branches[0]?.id ?? null) : null),
    );
    this.start.set(master ? placeChoiceOf(master.start) : null);
    this.end.set(master ? placeChoiceOf(master.end) : null);
    this.corridorKm.set(master?.corridor_km ?? DEFAULT_CORRIDOR_KM);
    this.cutoffTime.set(timeOfDay(master?.cutoff_time));
    this.pincodeText.set(master?.covered_pincodes?.join(', ') ?? '');
    this.driverId.set(master?.default_driver_id ?? null);
    this.vehicleId.set(master?.default_vehicle_id ?? null);
    this.byHand.set(false);
    this.searchNote.set(null);
    this.manualStart.set(EMPTY_TYPED_PLACE);
    this.manualEnd.set(EMPTY_TYPED_PLACE);
    this.error.set(null);
    this.saving.set(false);
  }
}
