import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ButtonDirective } from 'primeng/button';
import { Checkbox } from 'primeng/checkbox';
import { IconField } from 'primeng/iconfield';
import { InputIcon } from 'primeng/inputicon';
import { InputText } from 'primeng/inputtext';
import { Select } from 'primeng/select';
import {
  AdminCylinderTypeService,
  AdminWarehouseService,
  VendorBillService,
  VendorService,
  errorMessageFor,
  type CylinderTypeResponse,
  type VendorBillListItem,
  type VendorBillResponse,
  type VendorResponse,
  type WarehouseResponse,
} from '@lpg/shared/data-access';
import {
  DateRangeFilterComponent,
  ExportButtonComponent,
  HeaderTitlePortalDirective,
  PageActionsDirective,
  PageHeaderComponent,
  StatusChipCell,
  formatCurrencyInr,
  formatReportDate,
  type DateRangeValue,
} from '@lpg/shared/ui';
import { DataGridComponent, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import { PERMISSION_CHECKER } from '@lpg/shared/util';
import { BillDrawer } from './bill-drawer';
import { BillFormDrawer } from './bill-form-drawer';
import { InputGstDrawer } from './input-gst-drawer';

/** The server's largest page; more bills than this than are shown ask for narrower dates. */
const PAGE_LIMIT = 200;

type PaymentFilter = 'unpaid' | 'part_paid' | 'paid' | null;
type ReceiptFilter = 'none' | 'partial' | 'complete' | null;

/** A bill's row: a cancelled bill reads "Cancelled" rather than its payment state. */
type BillRow = VendorBillListItem & { state: string };

const STATE_LABELS = {
  unpaid: 'Unpaid',
  part_paid: 'Part paid',
  paid: 'Paid',
  cancelled: 'Cancelled',
};
const STATE_SEVERITIES = {
  unpaid: 'danger',
  part_paid: 'warn',
  paid: 'success',
  cancelled: 'secondary',
};
const STOCK_LABELS = { none: 'Not received', partial: 'Part received', complete: 'Received' };
const STOCK_SEVERITIES = { none: 'secondary', partial: 'warn', complete: 'success' };

/**
 * Purchases (feature 85): the bills vendors send for cylinders. Record a bill
 * first, then receive stock against it and pay it. Anyone who can read
 * inventory sees the list; recording and changing bills, payments and the input
 * GST summary need the purchases permissions.
 */
@Component({
  selector: 'lpg-purchases-page',
  standalone: true,
  imports: [
    FormsModule,
    ButtonDirective,
    Checkbox,
    IconField,
    InputIcon,
    InputText,
    Select,
    DataGridComponent,
    DateRangeFilterComponent,
    ExportButtonComponent,
    HeaderTitlePortalDirective,
    PageActionsDirective,
    PageHeaderComponent,
    BillDrawer,
    BillFormDrawer,
    InputGstDrawer,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="admin-page">
      <div class="page-header">
        <ng-template lpgHeaderTitlePortal>
          <lpg-page-header
            title="Purchases"
            subtitle="Bills from your cylinder vendors: record the bill, receive the stock, pay it."
          />
        </ng-template>
      </div>

      @if (canManage()) {
        <ng-template lpgPageActions>
          <button pButton severity="secondary" (click)="gstOpen.set(true)">
            <i class="pi pi-percentage"></i><span>Input GST</span>
          </button>
          <button pButton (click)="openRecord()">
            <i class="pi pi-plus"></i><span>Record a bill</span>
          </button>
        </ng-template>
      }

      @if (hasBills() || filtered()) {
        <div class="data-toolbar">
          <div class="data-toolbar__filters">
            <p-iconfield>
              <p-inputicon class="pi pi-search" />
              <input
                pInputText
                type="text"
                aria-label="Search bills"
                placeholder="Search bill number or vendor..."
                class="w-full"
                [ngModel]="searchText()"
                (ngModelChange)="onSearch($event)"
              />
            </p-iconfield>
            <p-select
              [filter]="true"
              [resetFilterOnHide]="true"
              [showClear]="true"
              ariaLabel="Vendor"
              placeholder="All vendors"
              [options]="vendors()"
              optionLabel="name"
              optionValue="id"
              [ngModel]="vendorId()"
              (ngModelChange)="vendorId.set($event); reload()"
              appendTo="body"
            />
            <p-select
              [filter]="true"
              [resetFilterOnHide]="true"
              [showClear]="true"
              ariaLabel="Payment"
              placeholder="Any payment"
              [options]="paymentOptions"
              optionLabel="label"
              optionValue="value"
              [ngModel]="paymentStatus()"
              (ngModelChange)="paymentStatus.set($event); reload()"
              appendTo="body"
            />
            <p-select
              [filter]="true"
              [resetFilterOnHide]="true"
              [showClear]="true"
              ariaLabel="Stock"
              placeholder="Any stock status"
              [options]="stockOptions"
              optionLabel="label"
              optionValue="value"
              [ngModel]="receiptStatus()"
              (ngModelChange)="receiptStatus.set($event); reload()"
              appendTo="body"
            />
            <lpg-date-range-filter
              ariaLabel="Bill dates"
              [from]="range().from"
              [to]="range().to"
              (rangeChange)="onRange($event)"
            />
            <label class="data-toolbar__check">
              <p-checkbox
                [binary]="true"
                inputId="show-cancelled"
                [ngModel]="includeCancelled()"
                (ngModelChange)="includeCancelled.set($event); reload()"
              />
              <span>Show cancelled</span>
            </label>
            <span class="data-toolbar__spacer"></span>
            <lpg-export-button (export)="grid()?.exportCsv('vendor-bills')" />
          </div>
        </div>
      }

      @if (!loading() && !loadError() && !hasBills() && !filtered()) {
        <div class="empty-state">
          <i class="pi pi-receipt empty-state__icon"></i>
          <p class="empty-state__title">No vendor bills yet</p>
          @if (canManage()) {
            <p class="empty-state__description">
              When a vendor sends a bill for cylinders, record it here first. Then receive the
              cylinders against it and note each payment.
            </p>
            <button pButton class="mt-4" (click)="openRecord()">
              <i class="pi pi-plus"></i><span>Record a bill</span>
            </button>
          } @else {
            <p class="empty-state__description">
              Bills are recorded by your accounts team. Ask them to record a vendor's bill before
              you receive its cylinders.
            </p>
          }
        </div>
      } @else {
        <section class="grid-section">
          <lpg-data-grid
            [rows]="rows()"
            [columns]="columns"
            [loading]="loading()"
            [error]="loadError()"
            (retry)="reload()"
            emptyTitle="No bills match"
            emptyMessage="Try different filters or dates."
            ariaLabel="Vendor bills"
          />
          @if (total() > rows().length) {
            <p class="page-lede" role="status">
              Showing the latest {{ rows().length }} of {{ total() }} bills. Choose narrower dates
              to see the rest.
            </p>
          }
        </section>
      }
    </div>

    <lpg-bill-drawer
      [(visible)]="billOpen"
      [bill]="selected()"
      [warehouses]="warehouses()"
      (changed)="onChanged($event)"
      (edit)="openEdit($event)"
    />
    <lpg-bill-form-drawer
      [(visible)]="formOpen"
      [bill]="editing()"
      [vendors]="activeVendors()"
      [cylinderTypes]="cylinderTypes()"
      (saved)="onSaved($event)"
    />
    <lpg-input-gst-drawer [(visible)]="gstOpen" />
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
      .data-toolbar__check {
        display: inline-flex;
        align-items: center;
        gap: var(--space-2);
      }
    `,
  ],
})
export class PurchasesPage implements OnInit {
  protected readonly grid = viewChild(DataGridComponent);
  private readonly billService = inject(VendorBillService);
  private readonly vendorService = inject(VendorService);
  private readonly cylinderTypeService = inject(AdminCylinderTypeService);
  private readonly warehouseService = inject(AdminWarehouseService);
  private readonly permissions = inject(PERMISSION_CHECKER);

  protected readonly paymentOptions = [
    { label: 'Unpaid', value: 'unpaid' },
    { label: 'Part paid', value: 'part_paid' },
    { label: 'Paid', value: 'paid' },
  ];
  protected readonly stockOptions = [
    { label: 'Not received', value: 'none' },
    { label: 'Part received', value: 'partial' },
    { label: 'Received', value: 'complete' },
  ];

  protected readonly bills = signal<VendorBillListItem[]>([]);
  protected readonly total = signal(0);
  protected readonly loading = signal(false);
  protected readonly loadError = signal<string | null>(null);
  protected readonly vendors = signal<VendorResponse[]>([]);
  protected readonly cylinderTypes = signal<CylinderTypeResponse[]>([]);
  protected readonly warehouses = signal<WarehouseResponse[]>([]);

  protected readonly searchText = signal('');
  protected readonly vendorId = signal<string | null>(null);
  protected readonly paymentStatus = signal<PaymentFilter>(null);
  protected readonly receiptStatus = signal<ReceiptFilter>(null);
  protected readonly range = signal<DateRangeValue>({ from: null, to: null });
  protected readonly includeCancelled = signal(false);

  protected readonly billOpen = signal(false);
  protected readonly formOpen = signal(false);
  protected readonly gstOpen = signal(false);
  protected readonly selected = signal<VendorBillResponse | null>(null);
  protected readonly editing = signal<VendorBillResponse | null>(null);

  /** Whether the agency has any bill at all, found on the first unfiltered load. */
  private readonly everHadBills = signal(false);
  protected readonly hasBills = computed(() => this.everHadBills() || this.bills().length > 0);
  protected readonly filtered = computed(
    () =>
      !!this.searchText().trim() ||
      !!this.vendorId() ||
      !!this.paymentStatus() ||
      !!this.receiptStatus() ||
      !!this.range().from ||
      this.includeCancelled(),
  );
  protected readonly activeVendors = computed(() => this.vendors().filter((v) => v.is_active));
  protected readonly canManage = computed(
    () => this.permissions()?.permissions?.has('purchases:manage') ?? false,
  );
  protected readonly rows = computed<BillRow[]>(() =>
    this.bills().map((bill) => ({
      ...bill,
      state: bill.is_cancelled ? 'cancelled' : bill.payment_status,
    })),
  );

  protected readonly columns: DataGridColumn<BillRow>[] = [
    {
      field: 'bill_number',
      header: 'Bill number',
      sortable: true,
      filterable: true,
      onLinkClick: (row) => this.open(row.id),
    },
    { field: 'vendor_name', header: 'Vendor', sortable: true, filterable: true, flex: 2 },
    {
      field: 'bill_date',
      header: 'Bill date',
      sortable: true,
      valueFormatter: (v) => formatReportDate(v),
    },
    {
      field: 'due_date',
      header: 'Due',
      sortable: true,
      valueFormatter: (v) => (v ? formatReportDate(v) : '—'),
    },
    {
      field: 'billed_quantity',
      header: 'Cylinders',
      numeric: true,
      valueFormatter: (_v, row) => `${row.received_quantity} of ${row.billed_quantity}`,
    },
    {
      field: 'total',
      header: 'Total',
      numeric: true,
      sortable: true,
      valueFormatter: (v) => formatCurrencyInr(v),
    },
    {
      field: 'balance_due',
      header: 'Balance due',
      numeric: true,
      sortable: true,
      valueFormatter: (_v, row) => (row.is_cancelled ? '—' : formatCurrencyInr(row.balance_due)),
    },
    {
      field: 'state',
      header: 'Payment',
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: { labelMap: STATE_LABELS, severityMap: STATE_SEVERITIES },
      valueFormatter: (v) => STATE_LABELS[v as keyof typeof STATE_LABELS] ?? String(v),
    },
    {
      field: 'receipt_status',
      header: 'Stock',
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: { labelMap: STOCK_LABELS, severityMap: STOCK_SEVERITIES },
      valueFormatter: (v) => STOCK_LABELS[v as keyof typeof STOCK_LABELS] ?? String(v),
    },
  ];

  private searchTimer: ReturnType<typeof setTimeout> | null = null;

  ngOnInit(): void {
    this.reload();
    this.vendorService.listVendors().subscribe({ next: (v) => this.vendors.set(v) });
    this.cylinderTypeService.listCylinderTypes().subscribe({
      next: (types) => this.cylinderTypes.set(types.filter((t) => t.is_active)),
    });
    this.warehouseService.listWarehouses().subscribe({
      next: (list) => this.warehouses.set(list.filter((w) => w.is_active)),
    });
  }

  /** Typing waits for a pause before asking the server again. */
  protected onSearch(text: string): void {
    this.searchText.set(text);
    if (this.searchTimer) clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => this.reload(), 300);
  }

  protected onRange(range: DateRangeValue): void {
    this.range.set(range);
    this.reload();
  }

  protected reload(): void {
    this.loading.set(true);
    this.loadError.set(null);
    this.billService
      .listBills({
        limit: PAGE_LIMIT,
        search: this.searchText().trim(),
        vendorId: this.vendorId(),
        paymentStatus: this.paymentStatus(),
        receiptStatus: this.receiptStatus(),
        dateFrom: this.range().from,
        dateTo: this.range().to,
        includeCancelled: this.includeCancelled(),
      })
      .subscribe({
        next: (page) => {
          this.bills.set(page.items);
          this.total.set(page.total);
          if (!this.filtered() && page.total > 0) this.everHadBills.set(true);
          this.loading.set(false);
        },
        error: (error: unknown) => {
          this.loadError.set(errorMessageFor(error));
          this.loading.set(false);
        },
      });
  }

  protected open(billId: string): void {
    this.billService.getBill(billId).subscribe({
      next: (bill) => {
        this.selected.set(bill);
        this.billOpen.set(true);
      },
    });
  }

  protected openRecord(): void {
    this.editing.set(null);
    this.formOpen.set(true);
  }

  protected openEdit(bill: VendorBillResponse): void {
    this.billOpen.set(false);
    this.editing.set(bill);
    this.formOpen.set(true);
  }

  /** A new or rewritten bill: show it, ready for the next step (receive stock, pay). */
  protected onSaved(bill: VendorBillResponse): void {
    this.selected.set(bill);
    this.billOpen.set(true);
    this.reload();
  }

  protected onChanged(bill: VendorBillResponse): void {
    this.selected.set(bill);
    this.reload();
  }
}
