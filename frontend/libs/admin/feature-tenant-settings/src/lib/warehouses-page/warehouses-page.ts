import { selectableByName, notBlank } from '@lpg/shared/util';
import { ConfirmationService } from 'primeng/api';
import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ButtonDirective } from 'primeng/button';
import { InputText } from 'primeng/inputtext';
import { Select } from 'primeng/select';
import { Drawer } from 'primeng/drawer';
import { IconField } from 'primeng/iconfield';
import { InputIcon } from 'primeng/inputicon';
import {
  AdminBranchService,
  AdminWarehouseService,
  NotifyService,
  type BranchResponse,
  type WarehouseResponse,
  errorMessageFor,
} from '@lpg/shared/data-access';
import {
  DrawerA11yDirective,
  ExportButtonComponent,
  FormFieldComponent,
  HeaderTitlePortalDirective,
  PageActionsDirective,
  PageHeaderComponent,
  StatusChipCell,
} from '@lpg/shared/ui';
import { DataGridComponent, rowActionsColumn, type DataGridColumn } from '@lpg/shared/ui/data-grid';

/** Warehouse list + create form — `tenant:configure`. */
@Component({
  selector: 'lpg-warehouses-page',
  standalone: true,
  imports: [
    ExportButtonComponent,
    PageActionsDirective,
    HeaderTitlePortalDirective,
    ReactiveFormsModule,
    ButtonDirective,
    InputText,
    DataGridComponent,
    FormFieldComponent,
    PageHeaderComponent,
    Select,
    Drawer,
    DrawerA11yDirective,
    IconField,
    InputIcon,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="admin-page">
      <div class="page-header">
        <ng-template lpgHeaderTitlePortal>
          <lpg-page-header
            title="Godowns"
            subtitle="Manage godown locations and branch assignments."
          />
        </ng-template>
      </div>

      @if (warehouses().length > 0) {
        <ng-template lpgPageActions>
          <button pButton (click)="openCreateDrawer()">
            <i class="pi pi-plus"></i><span>Add Godown</span>
          </button>
        </ng-template>
        <div class="data-toolbar">
          <div class="data-toolbar__filters">
            <p-iconfield>
              <p-inputicon class="pi pi-search" />
              <input
                pInputText
                type="text"
                aria-label="Search godowns"
                placeholder="Search godowns..."
                class="w-full"
                [value]="searchQuery()"
                (input)="searchQuery.set($any($event.target).value)"
              />
            </p-iconfield>
            <span class="data-toolbar__spacer"></span>
            <lpg-export-button (export)="exportCsv()" />
          </div>
        </div>
      }

      @if (!loading() && !loadError() && warehouses().length === 0) {
        <div class="empty-state">
          <i class="pi pi-building empty-state__icon"></i>
          <p class="empty-state__title">No godowns found</p>
          <p class="empty-state__description">Get started by adding your first godown location.</p>
          <button pButton class="mt-4" (click)="openCreateDrawer()">
            <i class="pi pi-plus"></i><span>Add Godown</span>
          </button>
        </div>
      } @else {
        <section class="grid-section">
          <lpg-data-grid
            [rows]="warehouses()"
            [columns]="columns"
            [loading]="loading()"
            [error]="loadError()"
            (retry)="reload()"
            [searchQuery]="searchQuery()"
            ariaLabel="Godowns"
          />
        </section>
      }

      <!-- Create Warehouse Drawer -->
      <p-drawer
        [(visible)]="createDrawerVisible"
        position="right"
        [modal]="true"
        [closeOnEscape]="true"
        header="Add a godown"
        styleClass="w-full"
        [style]="{ width: '100%', maxWidth: 'var(--drawer-width)' }"
      >
        <ng-template #content>
          <form
            id="addWarehouseForm"
            [formGroup]="form"
            (ngSubmit)="submit()"
            novalidate
            class="dialog-form"
          >
            <div class="dialog-form__fields">
              <p class="page-lede">
                Create a new godown location and assign it to an operating branch.
              </p>

              <lpg-form-field
                label="Branch"
                for="warehouse-branch"
                [control]="form.controls.branchId"
                [messages]="{ required: 'Branch is required.' }"
              >
                <p-select
                  [filter]="true"
                  [resetFilterOnHide]="true"
                  inputId="warehouse-branch"
                  formControlName="branchId"
                  [options]="selectableBranches()"
                  optionLabel="name"
                  optionValue="id"
                  appendTo="body"
                  [fluid]="true"
                >
                </p-select>
              </lpg-form-field>

              <lpg-form-field
                label="Name"
                for="warehouse-name"
                [control]="form.controls.name"
                [messages]="{ required: 'Godown name is required.' }"
              >
                <input
                  pInputText
                  id="warehouse-name"
                  type="text"
                  formControlName="name"
                  placeholder="e.g. Northside Depot"
                  [fluid]="true"
                />
              </lpg-form-field>

              <lpg-form-field
                label="Address"
                for="warehouse-address"
                [control]="form.controls.addressLine"
                [messages]="{ required: 'Address is required.' }"
              >
                <input
                  pInputText
                  id="warehouse-address"
                  type="text"
                  formControlName="addressLine"
                  placeholder="Full street address"
                  [fluid]="true"
                />
              </lpg-form-field>
            </div>
            <div class="modal-actions">
              <button
                pButton
                type="button"
                severity="secondary"
                (click)="createDrawerVisible.set(false)"
              >
                Cancel
              </button>
              <button pButton type="submit" [disabled]="submitting()">
                @if (submitting()) {
                  <i class="pi pi-spin pi-spinner"></i>
                }
                Save godown
              </button>
            </div>
          </form>
        </ng-template>
      </p-drawer>
    </div>
  `,
  styles: [
    `
      :host {
        display: block;
        block-size: 100%;
      }

      .admin-page {
        display: flex;
        flex-direction: column;
        block-size: 100%;
      }
    `,
  ],
})
export class WarehousesPage implements OnInit {
  private readonly grid = viewChild(DataGridComponent);

  /** DA-14: the grid as shown (filtered, sorted, formatted) as a CSV file. */
  protected exportCsv(): void {
    this.grid()?.exportCsv('warehouses');
  }

  private readonly formBuilder = inject(NonNullableFormBuilder);
  private readonly warehouseService = inject(AdminWarehouseService);
  private readonly branchService = inject(AdminBranchService);
  private readonly notify = inject(NotifyService);
  private readonly confirmation = inject(ConfirmationService);

  protected readonly warehouses = signal<WarehouseResponse[]>([]);
  protected readonly branches = signal<BranchResponse[]>([]);
  /** Only active, named branches can be picked (DA-19). */
  protected readonly selectableBranches = computed(() => selectableByName(this.branches()));
  protected readonly loading = signal(false);
  /** Set when the list failed to load — the grid shows it with Retry (QA DA-15). */
  protected readonly loadError = signal<string | null>(null);
  protected readonly searchQuery = signal('');

  protected readonly createDrawerVisible = signal(false);
  protected readonly submitting = signal(false);

  protected readonly columns: DataGridColumn<WarehouseResponse>[] = [
    { field: 'name', header: 'Name', sortable: true, filterable: true },
    { field: 'address_line', header: 'Address', sortable: true, filterable: true },
    {
      field: 'is_active',
      header: 'Status',
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: {
        labelMap: { true: 'Active', false: 'Inactive' },
        severityMap: { true: 'success', false: 'secondary' },
      },
      // What the quick search matches and a CSV download holds.
      valueFormatter: (value) => (value ? 'Active' : 'Inactive'),
    },
    rowActionsColumn<WarehouseResponse>([
      {
        icon: (row) => (row.is_active ? 'pi pi-ban' : 'pi pi-check-circle'),
        text: (row) => (row.is_active ? 'Deactivate' : 'Activate'),
        severity: (row) => (row.is_active ? 'danger' : 'primary'),
        label: (row) => `${row.is_active ? 'Deactivate' : 'Activate'} ${row.name}`,
        onAction: (row) => this.toggleActive(row),
      },
    ]),
  ];

  protected readonly form = this.formBuilder.group({
    branchId: ['', [Validators.required]],
    name: ['', [Validators.required, notBlank]],
    addressLine: ['', [Validators.required]],
  });

  ngOnInit(): void {
    this.branchService.listBranches().subscribe((branches) => this.branches.set(branches));
    this.reload();
  }

  protected reload(): void {
    this.loading.set(true);
    this.loadError.set(null);
    this.warehouseService.listWarehouses().subscribe({
      next: (warehouses) => {
        this.warehouses.set(warehouses);
        this.loading.set(false);
      },
      error: (error: unknown) => {
        this.loadError.set(errorMessageFor(error));
        this.loading.set(false);
      },
    });
  }

  protected openCreateDrawer(): void {
    this.form.reset();
    this.createDrawerVisible.set(true);
  }

  protected submit(): void {
    if (this.submitting()) {
      return;
    }
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }

    this.submitting.set(true);
    const { branchId, name, addressLine } = this.form.getRawValue();

    this.warehouseService.createWarehouse(branchId, name, addressLine).subscribe({
      next: () => {
        this.submitting.set(false);
        this.notify.success(`Godown "${name}" added.`);
        this.createDrawerVisible.set(false);
        this.form.reset();
        this.reload();
      },
      error: () => this.submitting.set(false),
    });
  }

  protected toggleActive(warehouse: WarehouseResponse): void {
    if (!warehouse.is_active) {
      this.setActive(warehouse, true);
      return;
    }
    this.confirmation.confirm({
      header: 'Deactivate godown?',
      message: `"${warehouse.name}" will no longer be offered in forms. You can activate it again later.`,
      acceptLabel: 'Deactivate',
      rejectLabel: 'Cancel',
      acceptButtonStyleClass: 'p-button-danger',
      accept: () => this.setActive(warehouse, false),
    });
  }

  private setActive(warehouse: WarehouseResponse, nextActive: boolean): void {
    this.warehouseService.setActive(warehouse.id, nextActive).subscribe({
      next: () => {
        this.notify.success(`"${warehouse.name}" ${nextActive ? 'activated' : 'deactivated'}.`);
        this.reload();
      },
    });
  }
}
