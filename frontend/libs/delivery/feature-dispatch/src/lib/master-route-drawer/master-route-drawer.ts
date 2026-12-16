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
  viewChild,
  afterNextRender,
  DestroyRef,
  Injector,
  type ElementRef,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ButtonDirective } from 'primeng/button';
import { Drawer } from 'primeng/drawer';
import { InputText } from 'primeng/inputtext';
import { Message } from 'primeng/message';
import { Select } from 'primeng/select';
import {
  DrawerA11yDirective,
  FormFieldComponent,
  SearchSelect,
  SectionCardComponent,
} from '@lpg/shared/ui';
import { DataGridComponent, rowActionsColumn, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import {
  CustomerService,
  DeliveryService,
  type BranchResponse,
  type CheckMasterRouteCustomersRequest,
  type CustomerResponse,
  type GeoPointSchema,
  type MasterRouteMemberResponse,
  type MasterRouteRequest,
  type MasterRouteResponse,
} from '@lpg/shared/data-access';
import {
  customerSearchFor,
  masterRouteError,
  memberAddress,
  memberColumns,
} from '../master-route-members';
import {
  EMPTY_LANDMARK,
  MIN_SEARCH_LENGTH,
  coordinatesInvalid,
  geoPointOf,
  isLocated,
  landmarkOf,
  landmarkPoint,
  placeChoiceOf,
  placeSearchFor,
  type Landmark,
  type PlaceChoice,
} from '../place-search';

const MAX_NAME_LENGTH = 120;
/** How long the table takes to draw its rows after the customers change. */
const SCROLL_AFTER_GRID_MS = 350;

/**
 * Keep a master route: a name, the road an agency drives again and again, and
 * the customers who ride it. A customer whose address is away from the road
 * between Start and End is flagged (they can still be kept on the route). The
 * day's trip is made from it later, in Dispatch, with the day's driver and van.
 *
 * When place search cannot be used the Start and End are typed as landmarks.
 */
@Component({
  selector: 'lpg-master-route-drawer',
  standalone: true,
  imports: [
    FormsModule,
    ButtonDirective,
    DataGridComponent,
    Drawer,
    DrawerA11yDirective,
    FormFieldComponent,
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
  private readonly customers = inject(CustomerService);
  private readonly injector = inject(Injector);
  private pendingScroll: ReturnType<typeof setTimeout> | undefined;
  /** The scrolling part of the form, so a customer just added can be brought into view. */
  private readonly fields = viewChild<ElementRef<HTMLElement>>('fields');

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
  protected readonly startLandmark = signal<Landmark>(EMPTY_LANDMARK);
  protected readonly endLandmark = signal<Landmark>(EMPTY_LANDMARK);

  /** The customers on the route, each marked against its road by the server. */
  protected readonly members = signal<MasterRouteMemberResponse[]>([]);
  protected readonly customerPick = signal<CustomerResponse | null>(null);
  protected readonly membersBusy = signal(false);
  /** False while a route being changed is still loading its customers. */
  protected readonly membersLoaded = signal(true);

  protected readonly saving = signal(false);
  protected readonly error = signal<string | null>(null);

  protected readonly maxNameLength = MAX_NAME_LENGTH;

  /** The name to call this route in a message. */
  private routeName(): string {
    return this.master()?.name ?? this.name().trim();
  }

  protected readonly editing = computed(() => this.master() !== null);
  protected readonly title = computed(() =>
    this.editing() ? 'Edit master route' : 'New master route',
  );
  protected readonly singleBranch = computed(() => this.branches().length === 1);

  protected readonly startPoint = computed<GeoPointSchema | null>(() =>
    !this.byHand() ? this.pointOf(this.start()) : landmarkPoint(this.startLandmark()),
  );
  protected readonly endPoint = computed<GeoPointSchema | null>(() =>
    !this.byHand() ? this.pointOf(this.end()) : landmarkPoint(this.endLandmark()),
  );
  /** Changes only when a map position does, not as a landmark's name is typed. */
  private readonly roadKey = computed(() =>
    [this.startPoint(), this.endPoint()]
      .map((point) => (point && isLocated(point) ? `${point.latitude},${point.longitude}` : '-'))
      .join('|'),
  );
  protected readonly startPinInvalid = computed(() => coordinatesInvalid(this.startLandmark()));
  protected readonly endPinInvalid = computed(() => coordinatesInvalid(this.endLandmark()));

  /** The customers away from the road between Start and End. */
  protected readonly offTheRoad = computed(() =>
    this.members().filter((member) => member.range_status === 'outside'),
  );
  protected readonly notChecked = computed(() =>
    this.members().filter((member) => (member.range_status ?? 'unchecked') === 'unchecked'),
  );
  protected readonly offTheRoadText = computed(() => {
    const away = this.offTheRoad();
    if (away.length === 0) return '';
    const who = away.map((m) => `${m.customer_name} (${m.distance_km?.toFixed(1)} km)`).join(', ');
    return (
      (away.length === 1 ? '1 address is' : `${away.length} addresses are`) +
      ` away from the road between Start and End: ${who}. You can still keep them on this route.`
    );
  });
  protected readonly notCheckedText = computed(() => {
    const count = this.notChecked().length;
    if (count === 0 || this.members().length === 0) return '';
    const why =
      this.startPoint() === null || this.endPoint() === null
        ? 'the Start and End are not both chosen yet'
        : 'the address has no map pin, or the Start or End is not on the map';
    return `${count === 1 ? '1 address' : `${count} addresses`} could not be checked: ${why}.`;
  });

  protected readonly canSave = computed(
    () =>
      !this.saving() &&
      this.membersLoaded() &&
      !this.membersBusy() &&
      this.name().trim() !== '' &&
      this.branchId() !== null &&
      this.startPoint() !== null &&
      this.endPoint() !== null,
  );

  protected readonly customerSearch = customerSearchFor(this.customers);

  protected readonly memberColumns: DataGridColumn<MasterRouteMemberResponse>[] = [
    ...memberColumns(),
    rowActionsColumn<MasterRouteMemberResponse>([
      {
        icon: 'pi pi-times',
        text: 'Remove',
        label: (row) => `Remove ${row.customer_name}, ${memberAddress(row)}, from this route`,
        severity: 'danger',
        onAction: (row) => this.removeMember(row),
      },
    ]),
  ];

  constructor() {
    inject(DestroyRef).onDestroy(() => clearTimeout(this.pendingScroll));
    // Every time the drawer opens it starts clean, or from the master route being changed.
    effect(() => {
      if (!this.visible()) return;
      untracked(() => this.reset());
    });
    // When the road changes, the customers are looked at against it again.
    effect(() => {
      this.roadKey();
      untracked(() => this.recheckMembers());
    });
  }

  protected readonly search = placeSearchFor(this.delivery, {
    onWorking: () => this.searchNote.set(null),
    onBlocked: (note) => {
      this.byHand.set(true);
      this.searchNote.set(note);
    },
  });

  protected readonly minSearchLength = MIN_SEARCH_LENGTH;
  protected readonly placeLabel = (place: PlaceChoice): string => place.label;
  protected readonly placeDetail = (place: PlaceChoice): string => place.pincode ?? '';

  protected onLandmarkChange(which: 'start' | 'end', field: keyof Landmark, value: string): void {
    const target = which === 'start' ? this.startLandmark : this.endLandmark;
    target.update((current) => ({ ...current, [field]: value }));
  }

  /** Typing places by hand starts from what is already chosen, so nothing is lost. */
  protected toggleByHand(): void {
    if (!this.byHand()) {
      this.startLandmark.set(this.landmarkFrom(this.start()));
      this.endLandmark.set(this.landmarkFrom(this.end()));
    }
    this.byHand.set(!this.byHand());
  }

  protected onCustomerPicked(customer: CustomerResponse | null): void {
    this.customerPick.set(null);
    if (customer === null) return;
    this.check({ customer_ids: [customer.id] }, 'add');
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
      address_ids: this.members().map((member) => member.address_id),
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
        this.error.set(masterRouteError(error, this.routeName()));
      },
    });
  }

  /**
   * After a customer is added, scroll down so the list shows them without a
   * manual scroll. The table draws its rows a moment after the form updates and
   * the form grows with them, so the scroll is repeated once they are drawn.
   */
  private showNewestMembers(): void {
    afterNextRender(() => this.scrollToEnd(true), { injector: this.injector });
    this.pendingScroll = setTimeout(() => this.scrollToEnd(false), SCROLL_AFTER_GRID_MS);
  }

  private scrollToEnd(smooth: boolean): void {
    const fields = this.fields()?.nativeElement;
    if (!fields) return;
    const calm = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if (typeof fields.scrollTo === 'function') {
      fields.scrollTo({ top: fields.scrollHeight, behavior: smooth && !calm ? 'smooth' : 'auto' });
    } else {
      fields.scrollTop = fields.scrollHeight;
    }
  }

  private removeMember(member: MasterRouteMemberResponse): void {
    this.members.update((all) => all.filter((m) => m.address_id !== member.address_id));
  }

  private pointOf(place: PlaceChoice | null): GeoPointSchema | null {
    return place === null ? null : geoPointOf(place);
  }

  private landmarkFrom(place: PlaceChoice | null): Landmark {
    return place === null
      ? EMPTY_LANDMARK
      : landmarkOf({ latitude: place.latitude, longitude: place.longitude, label: place.label });
  }

  /** What the server needs to say where an address sits against the road. */
  private road(): Pick<CheckMasterRouteCustomersRequest, 'start' | 'end' | 'via_points'> {
    return {
      start: this.startPoint() ?? undefined,
      end: this.endPoint() ?? undefined,
      via_points: this.master()?.via_points ?? [],
    };
  }

  private recheckMembers(): void {
    const ids = this.members().map((member) => member.address_id);
    if (!this.visible() || ids.length === 0) return;
    this.check({ address_ids: ids }, 'refresh');
  }

  /**
   * Ask the server where these addresses sit against the road. `add` puts the
   * customers' addresses on the list; `refresh` only updates the ones on it.
   */
  private check(
    which: Pick<CheckMasterRouteCustomersRequest, 'customer_ids' | 'address_ids'>,
    mode: 'add' | 'refresh',
  ): void {
    this.membersBusy.set(true);
    this.delivery.checkMasterRouteCustomers({ ...this.road(), ...which }).subscribe({
      next: ({ items }) => {
        this.membersBusy.set(false);
        this.members.update((current) => this.merged(current, items, mode));
        if (mode === 'add') this.showNewestMembers();
      },
      error: (error: unknown) => {
        this.membersBusy.set(false);
        this.error.set(masterRouteError(error, this.routeName()));
      },
    });
  }

  private merged(
    current: MasterRouteMemberResponse[],
    found: MasterRouteMemberResponse[],
    mode: 'add' | 'refresh',
  ): MasterRouteMemberResponse[] {
    const byId = new Map(found.map((item) => [item.address_id, item]));
    const updated = current.map((member) => byId.get(member.address_id) ?? member);
    if (mode === 'refresh') return updated;
    const have = new Set(current.map((member) => member.address_id));
    return [...updated, ...found.filter((item) => !have.has(item.address_id))];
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
    const startChoice = master ? placeChoiceOf(master.start) : null;
    const endChoice = master ? placeChoiceOf(master.end) : null;
    this.start.set(startChoice);
    this.end.set(endChoice);
    // A route with a landmark that is not on the map yet is shown as landmarks.
    const landmarksOnly = master !== null && !(isLocated(master.start) && isLocated(master.end));
    this.byHand.set(landmarksOnly);
    this.startLandmark.set(master ? landmarkOf(master.start) : EMPTY_LANDMARK);
    this.endLandmark.set(master ? landmarkOf(master.end) : EMPTY_LANDMARK);
    this.searchNote.set(null);
    this.members.set([]);
    this.customerPick.set(null);
    this.membersBusy.set(false);
    this.membersLoaded.set(master === null);
    this.error.set(null);
    this.saving.set(false);
    if (master !== null) this.loadMembers(master.id);
  }

  private loadMembers(masterRouteId: string): void {
    this.delivery.getMasterRoute(masterRouteId).subscribe({
      next: (detail) => {
        if (this.master()?.id !== masterRouteId) return;
        this.members.set(detail.members);
        this.membersLoaded.set(true);
      },
      error: (error: unknown) => this.error.set(masterRouteError(error, this.routeName())),
    });
  }
}
