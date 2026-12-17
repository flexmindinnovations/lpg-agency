import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ConfirmationService } from 'primeng/api';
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
  DeliveryService,
  NotifyService,
  errorMessageFor,
  isAppError,
  type BranchResponse,
  type MasterRouteResponse,
} from '@lpg/shared/data-access';
import { MasterRouteDetailDrawer } from '../master-route-detail-drawer/master-route-detail-drawer';
import { MasterRouteDrawer } from '../master-route-drawer/master-route-drawer';
import { masterRouteError } from '../master-route-members';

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
 * once and links the customers who always ride one. Starting a route each day,
 * with the day's driver and van, is done in Dispatch.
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
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './master-routes-page.html',
  styleUrl: './master-routes-page.css',
})
export class MasterRoutesPage implements OnInit {
  private readonly delivery = inject(DeliveryService);
  private readonly branchService = inject(AdminBranchService);
  private readonly notify = inject(NotifyService);
  private readonly confirmation = inject(ConfirmationService);

  protected readonly masters = signal<MasterRouteResponse[]>([]);
  protected readonly branches = signal<BranchResponse[]>([]);

  protected readonly loading = signal(false);
  protected readonly errorMessage = signal<string | null>(null);
  protected readonly searchQuery = signal('');
  protected readonly branchFilter = signal<string | null>(null);

  protected readonly showEditor = signal(false);
  protected readonly editing = signal<MasterRouteResponse | null>(null);
  protected readonly showDetail = signal(false);
  protected readonly detailId = signal<string | null>(null);
  protected readonly detailName = computed(
    () => this.masters().find((m) => m.id === this.detailId())?.name ?? null,
  );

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
      field: 'status',
      header: 'Status',
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: { labelMap: STATUS_LABELS, severityMap: STATUS_SEVERITY },
    },
    rowActionsColumn<MasterRouteRow>([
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
      {
        icon: 'pi pi-trash',
        text: 'Delete',
        label: (row) => `Delete ${row.name}`,
        severity: 'danger',
        onAction: (row) => this.confirmDelete(row),
      },
    ]),
  ];

  ngOnInit(): void {
    this.branchService.listBranches().subscribe({
      next: (branches) => this.branches.set(branches),
      error: () => this.errorMessage.set('Failed to load branches.'),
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

  /** A route no trip was ever started from can go; the server refuses one that has trips. */
  protected confirmDelete(master: MasterRouteResponse): void {
    this.confirmation.confirm({
      header: 'Delete master route?',
      message: `"${master.name}" and its customer list will be removed. This cannot be undone. A route that trips were started from cannot be deleted; switch it off instead.`,
      acceptLabel: 'Delete',
      rejectLabel: 'Cancel',
      acceptButtonStyleClass: 'p-button-danger',
      accept: () => this.delete(master),
    });
  }

  private delete(master: MasterRouteResponse): void {
    this.errorMessage.set(null);
    this.delivery.deleteMasterRoute(master.id).subscribe({
      next: () => {
        this.notify.success(`${master.name} is deleted.`);
        this.showDetail.set(false);
        this.load();
      },
      error: (error: unknown) => this.failed(error, master.id),
    });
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
      error: (error: unknown) => this.failed(error, id),
    });
  }

  /** A route that is gone is named, not shown by id, and the list is refreshed. */
  protected failed(error: unknown, id: string): void {
    this.errorMessage.set(masterRouteError(error, this.masters().find((m) => m.id === id)?.name));
    if (isAppError(error) && error.errorCode === 'RESOURCE_NOT_FOUND') {
      this.showDetail.set(false);
      this.load();
    }
  }
}
