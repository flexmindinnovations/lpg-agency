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

const MAX_NAME_LENGTH = 120;

/**
 * Keep a master route: a name and the road an agency drives again and again.
 * The customers who ride it are linked in its details. The day's trip is made
 * from it later, in Dispatch, with the day's driver and van.
 */
@Component({
  selector: 'lpg-master-route-drawer',
  standalone: true,
  imports: [
    FormsModule,
    ButtonDirective,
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
  /** The master route being changed; null starts a new one. */
  readonly master = input<MasterRouteResponse | null>(null);
  /** The branch the page is filtered to, if any; a new master route starts there. */
  readonly defaultBranchId = input<string | null>(null);

  readonly saved = output<MasterRouteResponse>();

  protected readonly name = signal('');
  protected readonly branchId = signal<string | null>(null);
  protected readonly start = signal<PlaceChoice | null>(null);
  protected readonly end = signal<PlaceChoice | null>(null);

  protected readonly byHand = signal(false);
  protected readonly searchNote = signal<string | null>(null);
  protected readonly manualStart = signal<TypedPlace>(EMPTY_TYPED_PLACE);
  protected readonly manualEnd = signal<TypedPlace>(EMPTY_TYPED_PLACE);

  protected readonly saving = signal(false);
  protected readonly error = signal<string | null>(null);

  protected readonly maxNameLength = MAX_NAME_LENGTH;
  protected readonly attribution = signal('Search by LocationIQ.com');

  protected readonly editing = computed(() => this.master() !== null);
  protected readonly title = computed(() =>
    this.editing() ? 'Edit master route' : 'New master route',
  );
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
      this.endPoint() !== null,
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
    this.byHand.set(false);
    this.searchNote.set(null);
    this.manualStart.set(EMPTY_TYPED_PLACE);
    this.manualEnd.set(EMPTY_TYPED_PLACE);
    this.error.set(null);
    this.saving.set(false);
  }
}
