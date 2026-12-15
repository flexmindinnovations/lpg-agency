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
import { map } from 'rxjs';
import { ButtonDirective } from 'primeng/button';
import { Checkbox } from 'primeng/checkbox';
import { Drawer } from 'primeng/drawer';
import { Message } from 'primeng/message';
import {
  DetailItemComponent,
  DetailListComponent,
  DrawerA11yDirective,
  FormFieldComponent,
  HasPermissionDirective,
  SearchSelect,
  SectionCardComponent,
  customerFacts,
} from '@lpg/shared/ui';
import { DataGridComponent, rowActionsColumn, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import {
  CustomerService,
  DeliveryService,
  errorMessageFor,
  type CustomerAddressResponse,
  type CustomerResponse,
  type MasterRouteDetailResponse,
  type MasterRouteMemberResponse,
} from '@lpg/shared/data-access';

/** How a master route's pincodes and cutoff read in the details. */
export function describeCutoff(value: string | null | undefined): string {
  if (!value) return "The agency's usual time";
  const [hours, minutes] = value.split(':');
  return `${hours}:${minutes}`;
}

function addressText(address: CustomerAddressResponse): string {
  return [address.line_1, address.area, address.city, address.pincode]
    .filter((part) => !!part)
    .join(', ');
}

/** The ticks on a customer's addresses: all of them, until staff untick some. */
interface AddressPick {
  readonly id: string;
  readonly text: string;
  readonly checked: boolean;
}

/**
 * One master route in full, and the customers whose orders always ride it. A
 * customer added here has their confirmed orders put on this route's trip for
 * the day first, before the road and pincode rules are tried.
 */
@Component({
  selector: 'lpg-master-route-detail-drawer',
  standalone: true,
  imports: [
    FormsModule,
    ButtonDirective,
    Checkbox,
    DataGridComponent,
    DetailItemComponent,
    DetailListComponent,
    Drawer,
    DrawerA11yDirective,
    FormFieldComponent,
    HasPermissionDirective,
    Message,
    SearchSelect,
    SectionCardComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './master-route-detail-drawer.html',
  styleUrl: './master-route-detail-drawer.css',
})
export class MasterRouteDetailDrawer {
  private readonly delivery = inject(DeliveryService);
  private readonly customers = inject(CustomerService);

  readonly visible = model(false);
  readonly masterRouteId = input<string | null>(null);
  /** Names for the usual driver and van, by id. */
  readonly driverNames = input<ReadonlyMap<string, string>>(new Map());
  readonly vehicleNames = input<ReadonlyMap<string, string>>(new Map());

  readonly editRequested = output<string>();
  readonly startRequested = output<string>();
  readonly activeChangeRequested = output<{ id: string; isActive: boolean }>();
  /** Customers were added or removed, so the list's counts are stale. */
  readonly membersChanged = output<void>();

  protected readonly detail = signal<MasterRouteDetailResponse | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal<string | null>(null);

  protected readonly customer = signal<CustomerResponse | null>(null);
  protected readonly picks = signal<AddressPick[]>([]);
  protected readonly adding = signal(false);

  protected readonly master = computed(() => this.detail()?.master_route ?? null);
  protected readonly members = computed(() => this.detail()?.members ?? []);
  protected readonly pickedIds = computed(() =>
    this.picks()
      .filter((pick) => pick.checked)
      .map((pick) => pick.id),
  );
  protected readonly describeCutoff = describeCutoff;

  protected readonly searchCustomers = (query: string) =>
    this.customers.list(0, 20, query || undefined).pipe(map((page) => page.items));
  protected readonly customerName = (customer: CustomerResponse) => customer.full_name;
  protected readonly customerFacts = customerFacts;

  protected readonly columns: DataGridColumn<MasterRouteMemberResponse>[] = [
    { field: 'customer_name', header: 'Customer', sortable: true },
    {
      field: 'line_1',
      header: 'Address',
      valueFormatter: (_value, row) =>
        [row.line_1, row.area, row.city].filter((part) => !!part).join(', '),
    },
    { field: 'pincode', header: 'Pincode', sortable: true, width: 110 },
    rowActionsColumn<MasterRouteMemberResponse>([
      {
        icon: 'pi pi-times',
        text: 'Remove',
        label: (row) => `Remove ${row.customer_name}, ${row.line_1}, from this route`,
        severity: 'danger',
        onAction: (row) => this.removeMember(row),
      },
    ]),
  ];

  constructor() {
    effect(() => {
      const id = this.masterRouteId();
      if (!this.visible() || id === null) return;
      this.customer.set(null);
      this.picks.set([]);
      this.load(id);
    });
  }

  protected pincodesText(pincodes: readonly string[] | undefined): string {
    return pincodes && pincodes.length > 0 ? pincodes.join(', ') : 'None';
  }

  protected driverName(id: string | null | undefined): string {
    return id ? (this.driverNames().get(id) ?? 'A driver') : 'None';
  }

  protected vehicleName(id: string | null | undefined): string {
    return id ? (this.vehicleNames().get(id) ?? 'A van') : 'None';
  }

  protected onCustomerPicked(customer: CustomerResponse | null): void {
    this.customer.set(customer);
    const riding = new Set(this.members().map((member) => member.address_id));
    this.picks.set(
      (customer?.addresses ?? [])
        .filter((address) => !riding.has(address.id))
        .map((address) => ({ id: address.id, text: addressText(address), checked: true })),
    );
  }

  protected togglePick(id: string, checked: boolean): void {
    this.picks.update((picks) =>
      picks.map((pick) => (pick.id === id ? { ...pick, checked } : pick)),
    );
  }

  protected addCustomer(): void {
    const id = this.masterRouteId();
    const customer = this.customer();
    if (id === null || customer === null || this.pickedIds().length === 0 || this.adding()) return;
    this.adding.set(true);
    this.error.set(null);
    this.delivery
      .addMasterRouteMembers(id, { customerId: customer.id, addressIds: this.pickedIds() })
      .subscribe({
        next: () => {
          this.adding.set(false);
          this.customer.set(null);
          this.picks.set([]);
          this.load(id);
          this.membersChanged.emit();
        },
        error: (error: unknown) => {
          this.adding.set(false);
          this.error.set(errorMessageFor(error));
        },
      });
  }

  private removeMember(member: MasterRouteMemberResponse): void {
    const id = this.masterRouteId();
    if (id === null) return;
    this.error.set(null);
    this.delivery.removeMasterRouteMember(id, member.address_id).subscribe({
      next: () => {
        this.load(id);
        this.membersChanged.emit();
      },
      error: (error: unknown) => this.error.set(errorMessageFor(error)),
    });
  }

  private load(id: string): void {
    this.loading.set(true);
    this.delivery.getMasterRoute(id).subscribe({
      next: (detail) => {
        this.detail.set(detail);
        this.loading.set(false);
      },
      error: (error: unknown) => {
        this.loading.set(false);
        this.error.set(errorMessageFor(error));
      },
    });
  }
}
