import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { ButtonDirective } from 'primeng/button';
import { IconField } from 'primeng/iconfield';
import { InputIcon } from 'primeng/inputicon';
import { InputText } from 'primeng/inputtext';
import { Message } from 'primeng/message';
import { Select } from 'primeng/select';
import {
  HasPermissionDirective,
  HeaderTitlePortalDirective,
  PageActionsDirective,
  PageHeaderComponent,
  StatusChipCell,
  type ChipSeverity,
} from '@lpg/shared/ui';
import { rowActionsColumn, DataGridComponent, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import {
  AdminBranchService,
  AdminEmployeeService,
  DeliveryService,
  NotifyService,
  errorMessageFor,
  type BranchResponse,
  type DriverResponse,
  type EmployeeResponse,
  type MasterRouteResponse,
  type RouteResponse,
  type VehicleResponse,
} from '@lpg/shared/data-access';
import {
  MasterRouteDetailDrawer,
  describeCutoff,
} from '../master-route-detail-drawer/master-route-detail-drawer';
import { MasterRouteDrawer, type CrewChoice } from '../master-route-drawer/master-route-drawer';
import { StartRouteDrawer, type StartCrewOption } from '../start-route-drawer/start-route-drawer';

/** A master route as a table row. */
interface MasterRouteRow extends MasterRouteResponse {
  readonly status: 'active' | 'off';
  readonly road: string;
}

const STATUS_LABELS: Record<string, string> = { active: 'On', off: 'Switched off' };
const STATUS_SEVERITY: Record<string, ChipSeverity> = { active: 'success', off: 'secondary' };

function dateOnly(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

/**
 * Routes: the roads an agency drives again and again. The admin keeps them here
 * once, links the customers who always ride one, and starts a route each day
 * with the day's driver and van. Dispatch then shows that day's trips.
 */
@Component({
  selector: 'lpg-master-routes-page',
  standalone: true,
  imports: [
    FormsModule,
    ButtonDirective,
    DataGridComponent,
    HasPermissionDirective,
    HeaderTitlePortalDirective,
    IconField,
    InputIcon,
    InputText,
    Message,
    MasterRouteDetailDrawer,
    MasterRouteDrawer,
    PageActionsDirective,
    PageHeaderComponent,
    Select,
    StartRouteDrawer,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './master-routes-page.html',
  styleUrl: './master-routes-page.css',
})
export class MasterRoutesPage implements OnInit {
  private readonly delivery = inject(DeliveryService);
  private readonly branchService = inject(AdminBranchService);
  private readonly employeeService = inject(AdminEmployeeService);
  private readonly notify = inject(NotifyService);
  private readonly router = inject(Router);

  protected readonly masters = signal<MasterRouteResponse[]>([]);
  protected readonly branches = signal<BranchResponse[]>([]);
  private readonly drivers = signal<DriverResponse[]>([]);
  private readonly employees = signal<EmployeeResponse[]>([]);
  private readonly vehicles = signal<VehicleResponse[]>([]);

  protected readonly loading = signal(false);
  protected readonly errorMessage = signal<string | null>(null);
  protected readonly searchQuery = signal('');
  protected readonly branchFilter = signal<string | null>(null);

  protected readonly showEditor = signal(false);
  protected readonly editing = signal<MasterRouteResponse | null>(null);
  protected readonly showDetail = signal(false);
  protected readonly detailId = signal<string | null>(null);
  protected readonly showStart = signal(false);
  protected readonly startId = signal<string | null>(null);

  protected readonly driverChoices = computed<StartCrewOption[]>(() => {
    const employees = new Map(this.employees().map((e) => [e.id, e]));
    return this.drivers().map((driver) => {
      const employee = employees.get(driver.employee_id);
      const label =
        driver.name ||
        (employee ? `${employee.first_name} ${employee.last_name}` : driver.employee_id);
      return { id: driver.id, label, disabled: false };
    });
  });
  protected readonly vehicleChoices = computed<StartCrewOption[]>(() =>
    this.vehicles().map((v) => ({
      id: v.id,
      label: `${v.make} ${v.model} (${v.registration_number})`,
      disabled: false,
    })),
  );
  protected readonly usualCrew = computed<{ drivers: CrewChoice[]; vehicles: CrewChoice[] }>(
    () => ({
      drivers: this.driverChoices(),
      vehicles: this.vehicleChoices(),
    }),
  );
  protected readonly driverNames = computed(
    () => new Map(this.driverChoices().map((c) => [c.id, c.label])),
  );
  protected readonly vehicleNames = computed(
    () => new Map(this.vehicleChoices().map((c) => [c.id, c.label])),
  );
  protected readonly startable = computed(() => this.masters().filter((m) => m.is_active));
  protected readonly singleBranch = computed(() => this.branches().length <= 1);

  protected readonly rows = computed<MasterRouteRow[]>(() => {
    const query = this.searchQuery().trim().toLowerCase();
    const branch = this.branchFilter();
    return this.masters()
      .filter((m) => branch === null || m.branch_id === branch)
      .filter(
        (m) =>
          query === '' ||
          m.name.toLowerCase().includes(query) ||
          (m.start.label ?? '').toLowerCase().includes(query) ||
          (m.end.label ?? '').toLowerCase().includes(query),
      )
      .map((m) => ({
        ...m,
        status: m.is_active ? 'active' : 'off',
        road: `${m.start.label || 'Start'} to ${m.end.label || 'End'}`,
      }));
  });

  protected readonly branchName = computed(
    () => new Map(this.branches().map((b) => [b.id, b.name])),
  );

  protected readonly columns: DataGridColumn<MasterRouteRow>[] = [
    {
      field: 'name',
      header: 'Route',
      sortable: true,
      filterable: true,
      onLinkClick: (row) => this.openDetail(row.id),
    },
    { field: 'road', header: 'Road', sortable: true, priority: 'low' },
    { field: 'member_count', header: 'Customers', sortable: true, numeric: true },
    {
      field: 'trips_on_day',
      header: 'Trips today',
      sortable: true,
      numeric: true,
    },
    {
      field: 'cutoff_time',
      header: 'Orders close at',
      priority: 'low',
      valueFormatter: (value) => describeCutoff(value as string | null),
    },
    {
      field: 'status',
      header: 'Status',
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: { labelMap: STATUS_LABELS, severityMap: STATUS_SEVERITY },
    },
    rowActionsColumn<MasterRouteRow>([
      {
        icon: 'pi pi-play',
        text: 'Start a trip',
        label: (row) => `Start a trip on ${row.name}`,
        onAction: (row) => this.openStart(row.id),
        visible: (row) => row.is_active,
      },
      {
        icon: 'pi pi-pencil',
        text: 'Edit',
        label: (row) => `Edit ${row.name}`,
        onAction: (row) => this.openEditor(row),
      },
      {
        icon: (row) => (row.is_active ? 'pi pi-ban' : 'pi pi-check'),
        text: (row) => (row.is_active ? 'Switch off' : 'Switch on'),
        label: (row) => `${row.is_active ? 'Switch off' : 'Switch on'} ${row.name}`,
        severity: (row) => (row.is_active ? 'danger' : 'primary'),
        onAction: (row) => this.setActive(row.id, !row.is_active),
      },
    ]),
  ];

  ngOnInit(): void {
    this.branchService.listBranches().subscribe({
      next: (branches) => this.branches.set(branches),
      error: () => this.errorMessage.set('Failed to load branches.'),
    });
    this.delivery.listDrivers(0, 200, undefined, 'active').subscribe({
      next: (page) => this.drivers.set(page.items),
      error: () => this.errorMessage.set('Failed to load drivers.'),
    });
    this.employeeService.listEmployees({ limit: 200, role: 'driver' }).subscribe({
      next: (page) => this.employees.set(page.items),
      error: () => this.errorMessage.set('Failed to load driver names.'),
    });
    this.delivery.listVehicles(0, 200, undefined, 'active').subscribe({
      next: (page) => this.vehicles.set(page.items),
      error: () => this.errorMessage.set('Failed to load vans.'),
    });
    this.load();
  }

  protected load(): void {
    this.loading.set(true);
    this.delivery.listMasterRoutes({ day: dateOnly(new Date()) }).subscribe({
      next: (page) => {
        this.masters.set(page.items);
        this.loading.set(false);
      },
      error: (error: unknown) => {
        this.errorMessage.set(errorMessageFor(error));
        this.loading.set(false);
      },
    });
  }

  protected onSearch(event: Event): void {
    this.searchQuery.set((event.target as HTMLInputElement).value);
  }

  protected openEditor(master: MasterRouteResponse | null): void {
    this.editing.set(master);
    this.showEditor.set(true);
  }

  protected openDetail(id: string): void {
    this.detailId.set(id);
    this.showDetail.set(true);
  }

  protected openStart(id: string | null): void {
    this.startId.set(id);
    this.showStart.set(true);
  }

  protected onSaved(master: MasterRouteResponse): void {
    this.notify.success(`${master.name} is saved. New trips use it from now on.`);
    this.load();
    if (this.showDetail() && this.detailId() === master.id) {
      // The details drawer reloads when it is shown again.
      this.showDetail.set(false);
      this.openDetail(master.id);
    }
  }

  protected editFromDetail(id: string): void {
    const master = this.masters().find((m) => m.id === id) ?? null;
    this.showDetail.set(false);
    this.openEditor(master);
  }

  protected startFromDetail(id: string): void {
    this.showDetail.set(false);
    this.openStart(id);
  }

  protected setActive(id: string, isActive: boolean): void {
    this.errorMessage.set(null);
    this.delivery.setMasterRouteActive(id, isActive).subscribe({
      next: (master) => {
        this.notify.success(
          isActive
            ? `${master.name} is on again.`
            : `${master.name} is switched off. Trips already started are not affected.`,
        );
        this.showDetail.set(false);
        this.load();
      },
      error: (error: unknown) => this.errorMessage.set(errorMessageFor(error)),
    });
  }

  protected onStarted(route: RouteResponse): void {
    this.notify.success(
      `Trip ${route.plan?.number ?? ''} is started. Open Dispatch to see it and add orders.`.replace(
        '  ',
        ' ',
      ),
    );
    this.load();
  }

  protected goToDispatch(): void {
    void this.router.navigate(['/dispatch']);
  }
}
