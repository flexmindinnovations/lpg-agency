import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { Router } from '@angular/router';
import { ConfirmationService } from 'primeng/api';
import { ButtonDirective } from 'primeng/button';
import { Drawer } from 'primeng/drawer';
import { IconField } from 'primeng/iconfield';
import { InputIcon } from 'primeng/inputicon';
import {
  NotifyService,
  VendorService,
  errorMessageFor,
  type VendorResponse,
} from '@lpg/shared/data-access';
import {
  DetailItemComponent,
  DetailListComponent,
  DrawerA11yDirective,
  ExportButtonComponent,
  HeaderTitlePortalDirective,
  PageActionsDirective,
  PageHeaderComponent,
  SectionCardComponent,
  StatusChipCell,
} from '@lpg/shared/ui';
import { DataGridComponent, rowActionsColumn, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import { PERMISSION_CHECKER } from '@lpg/shared/util';
import { omcLabel } from './vendor-form';

/**
 * The agency's cylinder suppliers (feature 84): OMCs, their bottling plants and
 * depots. Goods receipt picks one of these. Anyone who can read inventory sees
 * the list; adding, editing and deactivating need `tenant:configure`.
 */
@Component({
  selector: 'lpg-vendors-page',
  standalone: true,
  imports: [
    ExportButtonComponent,
    PageActionsDirective,
    HeaderTitlePortalDirective,
    ButtonDirective,
    DataGridComponent,
    PageHeaderComponent,
    SectionCardComponent,
    DetailListComponent,
    DetailItemComponent,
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
            title="Vendors"
            subtitle="The OMCs, plants and depots you receive cylinders from."
          />
        </ng-template>
      </div>

      @if (vendors().length > 0) {
        @if (canManage()) {
          <ng-template lpgPageActions>
            <button pButton (click)="openAdd()">
              <i class="pi pi-plus"></i><span>Add vendor</span>
            </button>
          </ng-template>
        }
        <div class="data-toolbar">
          <div class="data-toolbar__filters">
            <p-iconfield>
              <p-inputicon class="pi pi-search" />
              <input
                pInputText
                type="text"
                aria-label="Search vendors"
                placeholder="Search vendors..."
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

      @if (!loading() && !loadError() && vendors().length === 0) {
        <div class="empty-state">
          <i class="pi pi-shop empty-state__icon"></i>
          <p class="empty-state__title">No vendors yet</p>
          @if (canManage()) {
            <p class="empty-state__description">
              Add the OMC plants and depots you receive cylinders from. You choose one every time
              you record a goods receipt.
            </p>
            <button pButton class="mt-4" (click)="openAdd()">
              <i class="pi pi-plus"></i><span>Add vendor</span>
            </button>
          } @else {
            <p class="empty-state__description">
              Ask an admin to add the plants and depots you receive cylinders from. Goods receipts
              need one.
            </p>
          }
        </div>
      } @else {
        <section class="grid-section">
          <lpg-data-grid
            [rows]="vendors()"
            [columns]="columns()"
            [loading]="loading()"
            [error]="loadError()"
            (retry)="reload()"
            [searchQuery]="searchQuery()"
            ariaLabel="Vendors"
          />
        </section>
      }

      <p-drawer
        [(visible)]="drawerVisible"
        position="right"
        [modal]="true"
        [closeOnEscape]="true"
        [header]="drawerHeader()"
        styleClass="w-full"
        [style]="{ width: '100%', maxWidth: 'var(--drawer-width-wide)' }"
      >
        <ng-template #content>
          @if (selected(); as vendor) {
            <div class="detail-view">
              <div class="detail-view__fields">
                <lpg-section-card heading="Supplier">
                  <lpg-detail-list>
                    <lpg-detail-item label="OMC">{{ omcLabel(vendor.omc) }}</lpg-detail-item>
                    <lpg-detail-item label="Plant code">{{
                      vendor.plant_code ?? '—'
                    }}</lpg-detail-item>
                    <lpg-detail-item label="Status">{{
                      vendor.is_active ? 'Active' : 'Inactive'
                    }}</lpg-detail-item>
                  </lpg-detail-list>
                </lpg-section-card>
                <lpg-section-card heading="Contact and address">
                  <lpg-detail-list>
                    <lpg-detail-item label="Contact person">{{
                      vendor.contact_person ?? '—'
                    }}</lpg-detail-item>
                    <lpg-detail-item label="Phone">{{ vendor.phone }}</lpg-detail-item>
                    <lpg-detail-item label="Email">{{ vendor.email ?? '—' }}</lpg-detail-item>
                    <lpg-detail-item label="Address">{{
                      vendor.address_line ?? '—'
                    }}</lpg-detail-item>
                    <lpg-detail-item label="City">{{ vendor.city ?? '—' }}</lpg-detail-item>
                    <lpg-detail-item label="State">{{ vendor.state_name ?? '—' }}</lpg-detail-item>
                    <lpg-detail-item label="PIN code">{{ vendor.pincode ?? '—' }}</lpg-detail-item>
                  </lpg-detail-list>
                </lpg-section-card>
                <lpg-section-card heading="Tax and payment">
                  <lpg-detail-list>
                    <lpg-detail-item label="GSTIN">{{ vendor.gstin ?? '—' }}</lpg-detail-item>
                    <lpg-detail-item label="PAN">{{ vendor.pan ?? '—' }}</lpg-detail-item>
                    <lpg-detail-item label="Payment terms">{{
                      vendor.payment_terms ?? '—'
                    }}</lpg-detail-item>
                    <lpg-detail-item label="Bank">{{ vendor.bank_name ?? '—' }}</lpg-detail-item>
                    <lpg-detail-item label="Account number">{{
                      vendor.bank_account_masked ?? '—'
                    }}</lpg-detail-item>
                    <lpg-detail-item label="IFSC">{{ vendor.bank_ifsc ?? '—' }}</lpg-detail-item>
                  </lpg-detail-list>
                </lpg-section-card>
                @if (vendor.notes) {
                  <lpg-section-card heading="Notes">
                    <p class="page-lede">{{ vendor.notes }}</p>
                  </lpg-section-card>
                }
              </div>
              <div class="modal-actions">
                <button pButton type="button" severity="secondary" (click)="closeDrawer()">
                  Close
                </button>
              </div>
            </div>
          }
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
export class VendorsPage implements OnInit {
  private readonly grid = viewChild(DataGridComponent);
  private readonly router = inject(Router);
  private readonly vendorService = inject(VendorService);
  private readonly notify = inject(NotifyService);
  private readonly confirmation = inject(ConfirmationService);
  private readonly permissions = inject(PERMISSION_CHECKER);

  protected readonly omcLabel = omcLabel;

  protected readonly vendors = signal<VendorResponse[]>([]);
  protected readonly loading = signal(false);
  protected readonly loadError = signal<string | null>(null);
  protected readonly searchQuery = signal('');

  protected readonly drawerVisible = signal(false);
  protected readonly selected = signal<VendorResponse | null>(null);

  /** Only an admin may add, edit or deactivate; everyone else reads. */
  protected readonly canManage = computed(
    () => this.permissions()?.permissions?.has('tenant:configure') ?? false,
  );

  protected readonly drawerHeader = computed(() => this.selected()?.name ?? 'Vendor');

  protected readonly columns = computed<DataGridColumn<VendorResponse>[]>(() => {
    const columns: DataGridColumn<VendorResponse>[] = [
      {
        field: 'name',
        header: 'Name',
        sortable: true,
        filterable: true,
        flex: 2,
        onLinkClick: (row) => this.open(row),
      },
      {
        field: 'omc',
        header: 'OMC',
        sortable: true,
        filterable: true,
        valueFormatter: (value) => omcLabel(String(value)),
      },
      { field: 'plant_code', header: 'Plant code', sortable: true, filterable: true },
      { field: 'city', header: 'City', sortable: true, filterable: true },
      { field: 'phone', header: 'Phone', filterable: true },
      {
        field: 'is_active',
        header: 'Status',
        sortable: true,
        cellRenderer: StatusChipCell,
        cellRendererParams: {
          labelMap: { true: 'Active', false: 'Inactive' },
          severityMap: { true: 'success', false: 'secondary' },
        },
        valueFormatter: (value) => (value ? 'Active' : 'Inactive'),
      },
    ];
    if (this.canManage()) {
      columns.push(
        rowActionsColumn<VendorResponse>([
          {
            icon: (row) => (row.is_active ? 'pi pi-ban' : 'pi pi-check-circle'),
            text: (row) => (row.is_active ? 'Deactivate' : 'Activate'),
            severity: (row) => (row.is_active ? 'danger' : 'primary'),
            label: (row) => `${row.is_active ? 'Deactivate' : 'Activate'} ${row.name}`,
            onAction: (row) => this.toggleActive(row),
          },
        ]),
      );
    }
    return columns;
  });

  ngOnInit(): void {
    this.reload();
  }

  protected exportCsv(): void {
    this.grid()?.exportCsv('vendors');
  }

  protected reload(): void {
    this.loading.set(true);
    this.loadError.set(null);
    this.vendorService.listVendors().subscribe({
      next: (vendors) => {
        this.vendors.set(vendors);
        this.loading.set(false);
      },
      error: (error: unknown) => {
        this.loadError.set(errorMessageFor(error));
        this.loading.set(false);
      },
    });
  }

  protected openAdd(): void {
    void this.router.navigate(['/vendors/new']);
  }

  /** The name link: an admin edits on the stepper page, anyone else reads. */
  protected open(vendor: VendorResponse): void {
    if (this.canManage()) {
      void this.router.navigate(['/vendors', vendor.id, 'edit']);
      return;
    }
    this.selected.set(vendor);
    this.drawerVisible.set(true);
  }

  protected closeDrawer(): void {
    this.drawerVisible.set(false);
  }

  protected toggleActive(vendor: VendorResponse): void {
    if (!vendor.is_active) {
      this.setActive(vendor, true);
      return;
    }
    this.confirmation.confirm({
      header: 'Deactivate vendor?',
      message: `"${vendor.name}" will no longer be offered on new goods receipts. Receipts already recorded keep it. You can activate it again later.`,
      acceptLabel: 'Deactivate',
      rejectLabel: 'Cancel',
      acceptButtonStyleClass: 'p-button-danger',
      accept: () => this.setActive(vendor, false),
    });
  }

  private setActive(vendor: VendorResponse, nextActive: boolean): void {
    this.vendorService.setActive(vendor.id, nextActive).subscribe({
      next: () => {
        this.notify.success(`"${vendor.name}" ${nextActive ? 'activated' : 'deactivated'}.`);
        this.reload();
      },
    });
  }
}
