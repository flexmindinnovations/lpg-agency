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
import { DatePipe } from '@angular/common';
import { Observable, catchError, map, of, tap } from 'rxjs';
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
  isAppError,
  toAppError,
  type BranchResponse,
  type CreateRouteRequest,
  type GeoPointSchema,
  type RouteResponse,
} from '@lpg/shared/data-access';

/** A place picked from the search, or typed by hand. */
export interface PlaceChoice {
  readonly id: string;
  readonly label: string;
  readonly latitude: number;
  readonly longitude: number;
  readonly pincode: string | null;
}

/** A driver or van the office can pick; `disabled` when already on a trip. */
export interface CrewOption {
  readonly id: string;
  readonly label: string;
  readonly disabled: boolean;
}

/** What the search box needs before it asks the server. */
export const MIN_SEARCH_LENGTH = 3;
/** India time, where every agency's day starts and ends. */
const INDIA_OFFSET = '+05:30';
const DEFAULT_CORRIDOR_KM = 3;
const MAX_CORRIDOR_KM = 25;
const PINCODE = /^[1-9][0-9]{5}$/;

/** The server says no more searches today, or the map service is down. */
const SEARCH_BLOCKED_CODES = new Set(['PLACE_SEARCH_LIMIT_REACHED', 'PLACE_SEARCH_UNAVAILABLE']);

/** The error's code, whether the HTTP pipeline already made an `AppError` of it or not. */
function appErrorCode(error: unknown): string | null {
  if (error instanceof HttpErrorResponse) return toAppError(error).errorCode;
  return isAppError(error) ? error.errorCode : null;
}

function dateOnly(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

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
  protected readonly start = signal<PlaceChoice | null>(null);
  protected readonly end = signal<PlaceChoice | null>(null);
  protected readonly corridorKm = signal<number>(DEFAULT_CORRIDOR_KM);
  protected readonly cutoffTime = signal<Date | null>(null);
  protected readonly pincodeText = signal('');

  /** Staff type the places in when the map service can't be asked. */
  protected readonly byHand = signal(false);
  protected readonly searchNote = signal<string | null>(null);
  protected readonly manualStart = signal<{
    label: string;
    latitude: number | null;
    longitude: number | null;
  }>({
    label: '',
    latitude: null,
    longitude: null,
  });
  protected readonly manualEnd = signal<{
    label: string;
    latitude: number | null;
    longitude: number | null;
  }>({
    label: '',
    latitude: null,
    longitude: null,
  });

  protected readonly saving = signal(false);
  protected readonly error = signal<string | null>(null);

  protected readonly maxCorridorKm = MAX_CORRIDOR_KM;
  protected readonly minSearchLength = MIN_SEARCH_LENGTH;
  protected readonly attribution = signal('Search by LocationIQ.com');

  protected readonly pincodes = computed(() => parsePincodes(this.pincodeText()));
  protected readonly singleBranch = computed(() => this.branches().length === 1);

  protected readonly startPoint = computed(() => this.pointOf(this.start(), this.manualStart()));
  protected readonly endPoint = computed(() => this.pointOf(this.end(), this.manualEnd()));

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
  }

  /** The search the two place boxes share; shorter than three letters asks nothing. */
  protected readonly search = (query: string): Observable<readonly PlaceChoice[]> => {
    if (query.trim().length < MIN_SEARCH_LENGTH) return of([]);
    return this.delivery.searchPlaces(query.trim()).pipe(
      tap((response) => {
        this.searchNote.set(null);
        if (response.attribution) this.attribution.set(response.attribution);
      }),
      map((response) =>
        response.items.map((item) => ({
          id: `${item.latitude},${item.longitude}`,
          label: item.label,
          latitude: item.latitude,
          longitude: item.longitude,
          pincode: item.pincode ?? null,
        })),
      ),
      catchError((error: unknown) => {
        const code = appErrorCode(error);
        if (code !== null && SEARCH_BLOCKED_CODES.has(code)) {
          this.byHand.set(true);
          this.searchNote.set(
            code === 'PLACE_SEARCH_LIMIT_REACHED'
              ? "Today's place searches are used up. Type the start and end by hand."
              : 'Place search is not available right now. Type the start and end by hand.',
          );
        }
        return of([]);
      }),
    );
  };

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
    field: 'label' | 'latitude' | 'longitude',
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

  private pointOf(
    place: PlaceChoice | null,
    typed: { label: string; latitude: number | null; longitude: number | null },
  ): GeoPointSchema | null {
    if (!this.byHand() && place !== null) {
      return { latitude: place.latitude, longitude: place.longitude, label: place.label };
    }
    const { latitude, longitude, label } = typed;
    const valid =
      latitude !== null &&
      longitude !== null &&
      Math.abs(latitude) <= 90 &&
      Math.abs(longitude) <= 180 &&
      label.trim() !== '';
    return valid ? { latitude, longitude, label: label.trim() } : null;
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
    this.manualStart.set({ label: '', latitude: null, longitude: null });
    this.manualEnd.set({ label: '', latitude: null, longitude: null });
    this.error.set(null);
    this.saving.set(false);
  }
}
