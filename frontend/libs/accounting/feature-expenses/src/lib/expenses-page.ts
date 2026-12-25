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
import { Router } from '@angular/router';
import { ButtonDirective } from 'primeng/button';
import { Checkbox } from 'primeng/checkbox';
import { IconField } from 'primeng/iconfield';
import { InputIcon } from 'primeng/inputicon';
import { InputText } from 'primeng/inputtext';
import { Select } from 'primeng/select';
import {
  DeliveryService,
  ExpenseCategoryService,
  ExpenseService,
  errorMessageFor,
  type ExpenseCategoryResponse,
  type ExpenseResponse,
  type ExpenseSummaryResponse,
  type LedgerEntryResponse,
  type VehicleResponse,
} from '@lpg/shared/data-access';
import {
  DateRangeFilterComponent,
  ExportButtonComponent,
  HeaderTitlePortalDirective,
  PageActionsDirective,
  PageHeaderComponent,
  SectionCardComponent,
  StatCardComponent,
  StatusChipCell,
  formatCurrencyInr,
  formatReportDate,
  type DateRangeValue,
} from '@lpg/shared/ui';
import { DataGridComponent, rowActionsColumn, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import { PERMISSION_CHECKER, toIsoDate } from '@lpg/shared/util';
import { ExpenseDetailDrawer } from './expense-detail-drawer';
import { ExpenseFormDrawer } from './expense-form-drawer';
import {
  MODE_LABELS,
  PAYMENT_MODES,
  STATE_LABELS,
  STATE_SEVERITIES,
  VENDOR_PURCHASES,
  type PaymentMode,
  type RowState,
} from './expense-labels';

/** The server's largest page; more than this asks for narrower dates. */
const PAGE_LIMIT = 200;
/** The longest period the summary covers. */
const MAX_SUMMARY_DAYS = 366;

/** A row of the list: an expense, or a payment made to a vendor. */
type ExpenseRow = LedgerEntryResponse & { label: string; state: RowState };

function startOfThisMonth(): string {
  const now = new Date();
  return toIsoDate(new Date(now.getFullYear(), now.getMonth(), 1)) as string;
}

function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000);
}

/**
 * Expenses (feature 87): what the agency spends that is not a vendor bill. A
 * summary of the chosen dates sits above the list; each payment to a vendor
 * shows on the day it was paid, read-only, with a link to its bill. Anyone with
 * `expenses:read` sees the page; recording and changing needs `expenses:manage`
 * and voiding needs an agency admin.
 */
@Component({
  selector: 'lpg-expenses-page',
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
    SectionCardComponent,
    StatCardComponent,
    ExpenseDetailDrawer,
    ExpenseFormDrawer,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="admin-page">
      <div class="page-header">
        <ng-template lpgHeaderTitlePortal>
          <lpg-page-header
            title="Expenses"
            subtitle="What you spend on running the agency: fuel, repairs, rent and the rest."
          />
        </ng-template>
      </div>

      @if (canManage()) {
        <ng-template lpgPageActions>
          <button pButton (click)="openAdd()">
            <i class="pi pi-plus"></i><span>Add expense</span>
          </button>
        </ng-template>
      }

      @if (summary(); as s) {
        <section class="expenses__totals" aria-label="Spending in the chosen dates">
          <lpg-stat-card
            label="Total spent"
            [value]="money(s.total)"
            icon="pi pi-wallet"
            tone="primary"
            [caption]="periodLabel()"
          />
          <lpg-stat-card
            label="Expenses"
            [value]="money(s.expenses_total)"
            icon="pi pi-receipt"
            tone="info"
          />
          @if (s.vendor_purchases_included) {
            <lpg-stat-card
              label="Vendor purchases"
              [value]="money(s.vendor_purchases_total)"
              icon="pi pi-shop"
              tone="neutral"
              [caption]="paymentsCaption(s.vendor_payment_count)"
            />
          }
        </section>

        @if (s.by_category.length > 0 || s.by_vehicle.length > 0) {
          <div class="expenses__breakdowns">
            @if (s.by_category.length > 0) {
              <lpg-section-card heading="By category">
                <lpg-data-grid
                  [rows]="s.by_category"
                  [columns]="categoryColumns"
                  [autoHeight]="true"
                  [pageSize]="0"
                  ariaLabel="Spending by category"
                />
              </lpg-section-card>
            }
            @if (s.by_vehicle.length > 0) {
              <lpg-section-card heading="By vehicle">
                <lpg-data-grid
                  [rows]="s.by_vehicle"
                  [columns]="vehicleColumns"
                  [autoHeight]="true"
                  [pageSize]="0"
                  ariaLabel="Spending by vehicle"
                />
              </lpg-section-card>
            }
          </div>
        }
      }

      @if (hasEntries() || filtered()) {
        <div class="data-toolbar">
          <div class="data-toolbar__filters">
            <p-iconfield>
              <p-inputicon class="pi pi-search" />
              <input
                pInputText
                type="text"
                aria-label="Search expenses"
                placeholder="Search who was paid, reference, notes..."
                class="w-full"
                [ngModel]="searchText()"
                (ngModelChange)="onSearch($event)"
              />
            </p-iconfield>
            <p-select
              [filter]="true"
              [resetFilterOnHide]="true"
              [showClear]="true"
              ariaLabel="Category"
              placeholder="All categories"
              [options]="categories()"
              optionLabel="name"
              optionValue="id"
              [ngModel]="categoryId()"
              (ngModelChange)="categoryId.set($event); reload()"
              appendTo="body"
            />
            @if (vehicles().length > 0) {
              <p-select
                [filter]="true"
                [resetFilterOnHide]="true"
                [showClear]="true"
                ariaLabel="Vehicle"
                placeholder="All vehicles"
                [options]="vehicles()"
                optionLabel="registration_number"
                optionValue="id"
                [ngModel]="vehicleId()"
                (ngModelChange)="vehicleId.set($event); reload()"
                appendTo="body"
              />
            }
            <p-select
              [filter]="true"
              [resetFilterOnHide]="true"
              [showClear]="true"
              ariaLabel="Paid by"
              placeholder="Any payment mode"
              [options]="modes"
              optionLabel="label"
              optionValue="value"
              [ngModel]="mode()"
              (ngModelChange)="mode.set($event); reload()"
              appendTo="body"
            />
            <lpg-date-range-filter
              ariaLabel="Expense dates"
              [from]="range().from"
              [to]="range().to"
              (rangeChange)="onRange($event)"
            />
            <span class="data-toolbar__check">
              <p-checkbox
                [binary]="true"
                inputId="show-voided"
                [ngModel]="includeVoided()"
                (ngModelChange)="includeVoided.set($event); reload()"
              />
              <label for="show-voided">Show voided</label>
            </span>
            <span class="data-toolbar__spacer"></span>
            <lpg-export-button (export)="grid()?.exportCsv('expenses')" />
          </div>
        </div>
      }

      @if (!loading() && !loadError() && !hasEntries() && !filtered()) {
        <div class="empty-state">
          <i class="pi pi-wallet empty-state__icon"></i>
          <p class="empty-state__title">No expenses yet</p>
          @if (canManage()) {
            <p class="empty-state__description">
              Note what you spend on running the agency, such as fuel, repairs or rent, and see
              where the money goes each month.
            </p>
            <button pButton class="mt-4" (click)="openAdd()">
              <i class="pi pi-plus"></i><span>Add expense</span>
            </button>
          } @else {
            <p class="empty-state__description">
              Expenses are noted by your accounts team. They will show here once they are added.
            </p>
          }
        </div>
      } @else {
        <section class="grid-section">
          <lpg-data-grid
            [rows]="rows()"
            [columns]="columns()"
            [loading]="loading()"
            [error]="loadError()"
            (retry)="reload()"
            emptyTitle="No expenses match"
            emptyMessage="Try different filters or dates."
            ariaLabel="Expenses"
          />
          @if (total() > rows().length) {
            <p class="page-lede" role="status">
              Showing the latest {{ rows().length }} of {{ total() }} entries. Choose narrower dates
              to see the rest.
            </p>
          }
        </section>
      }
    </div>

    <lpg-expense-detail-drawer
      [(visible)]="detailOpen"
      [(voiding)]="voidOpen"
      [expense]="selected()"
      (edit)="openEdit($event)"
      (voided)="onChanged($event)"
    />
    <lpg-expense-form-drawer
      [(visible)]="formOpen"
      [expense]="editing()"
      [categories]="categories()"
      [vehicles]="vehicles()"
      (saved)="onChanged($event)"
    />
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
      .expenses__totals {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr));
        gap: var(--spacing-md);
        margin-block-end: var(--spacing-md);
      }
      .expenses__breakdowns {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(20rem, 1fr));
        gap: var(--spacing-md);
        margin-block-end: var(--spacing-md);
      }
      .data-toolbar__check {
        display: inline-flex;
        align-items: center;
        gap: var(--spacing-sm);
      }
    `,
  ],
})
export class ExpensesPage implements OnInit {
  protected readonly grid = viewChild(DataGridComponent);
  private readonly expenseService = inject(ExpenseService);
  private readonly categoryService = inject(ExpenseCategoryService);
  private readonly deliveryService = inject(DeliveryService);
  private readonly router = inject(Router);
  private readonly permissions = inject(PERMISSION_CHECKER);

  protected readonly modes = PAYMENT_MODES;

  protected readonly entries = signal<LedgerEntryResponse[]>([]);
  protected readonly total = signal(0);
  protected readonly loading = signal(false);
  protected readonly loadError = signal<string | null>(null);
  protected readonly categories = signal<ExpenseCategoryResponse[]>([]);
  protected readonly vehicles = signal<VehicleResponse[]>([]);
  protected readonly summary = signal<ExpenseSummaryResponse | null>(null);

  protected readonly searchText = signal('');
  protected readonly categoryId = signal<string | null>(null);
  protected readonly vehicleId = signal<string | null>(null);
  protected readonly mode = signal<PaymentMode | null>(null);
  protected readonly range = signal<DateRangeValue>({ from: startOfThisMonth(), to: null });
  protected readonly includeVoided = signal(false);

  protected readonly detailOpen = signal(false);
  protected readonly voidOpen = signal(false);
  protected readonly formOpen = signal(false);
  protected readonly selected = signal<ExpenseResponse | null>(null);
  protected readonly editing = signal<ExpenseResponse | null>(null);

  /** Whether the agency has any entry at all, found on the first unfiltered load. */
  private readonly everHadEntries = signal(false);
  protected readonly hasEntries = computed(
    () => this.everHadEntries() || this.entries().length > 0,
  );
  protected readonly filtered = computed(
    () =>
      !!this.searchText().trim() ||
      !!this.categoryId() ||
      !!this.vehicleId() ||
      !!this.mode() ||
      this.range().from !== startOfThisMonth() ||
      !!this.range().to ||
      this.includeVoided(),
  );

  private has(code: string): boolean {
    return this.permissions()?.permissions?.has(code) ?? false;
  }
  protected readonly canManage = computed(() => this.has('expenses:manage'));
  protected readonly canVoid = computed(() => this.has('tenant:configure'));

  protected readonly rows = computed<ExpenseRow[]>(() =>
    this.entries().map((entry) => ({
      ...entry,
      label: entry.source === 'vendor_payment' ? VENDOR_PURCHASES : (entry.category_name ?? '—'),
      state:
        entry.source === 'vendor_payment'
          ? 'vendor_payment'
          : entry.is_voided
            ? 'voided'
            : 'expense',
    })),
  );

  protected readonly columns = computed<DataGridColumn<ExpenseRow>[]>(() => [
    {
      field: 'entry_date',
      header: 'Date',
      sortable: true,
      valueFormatter: (v) => formatReportDate(v),
    },
    {
      field: 'label',
      header: 'Category',
      sortable: true,
      filterable: true,
      flex: 2,
      onLinkClick: (row) => this.open(row),
    },
    {
      field: 'paid_to',
      header: 'Paid to',
      sortable: true,
      filterable: true,
      flex: 2,
      valueFormatter: (v) => (v ? String(v) : '—'),
    },
    {
      field: 'vehicle_registration',
      header: 'Vehicle',
      sortable: true,
      valueFormatter: (v) => (v ? String(v) : '—'),
    },
    {
      field: 'mode',
      header: 'Paid by',
      sortable: true,
      valueFormatter: (v) => MODE_LABELS[String(v)] ?? String(v),
    },
    {
      field: 'amount',
      header: 'Amount',
      numeric: true,
      sortable: true,
      minWidth: 140,
      valueFormatter: (v) => formatCurrencyInr(v),
    },
    {
      field: 'state',
      header: 'Status',
      sortable: true,
      minWidth: 160,
      cellRenderer: StatusChipCell,
      cellRendererParams: { labelMap: STATE_LABELS, severityMap: STATE_SEVERITIES },
      valueFormatter: (v) => STATE_LABELS[v as RowState] ?? String(v),
    },
    rowActionsColumn<ExpenseRow>([
      {
        icon: 'pi pi-pencil',
        text: 'Change',
        label: (row) => `Change the expense of ${formatCurrencyInr(row.amount)} on ${row.label}`,
        visible: (row) => row.state === 'expense' && this.canManage(),
        onAction: (row) => this.openEditFor(row.id),
      },
      {
        icon: 'pi pi-ban',
        text: 'Void',
        label: (row) => `Void the expense of ${formatCurrencyInr(row.amount)} on ${row.label}`,
        severity: 'danger',
        visible: (row) => row.state === 'expense' && this.canVoid(),
        onAction: (row) => this.openVoidFor(row.id),
      },
    ]),
  ]);

  protected readonly categoryColumns: DataGridColumn<{
    name: string;
    total: string;
    count: number;
  }>[] = [
    { field: 'name', header: 'Category', flex: 2 },
    { field: 'count', header: 'Entries', numeric: true, minWidth: 90 },
    {
      field: 'total',
      header: 'Spent',
      numeric: true,
      minWidth: 130,
      valueFormatter: (v) => formatCurrencyInr(v),
    },
  ];
  protected readonly vehicleColumns: DataGridColumn<{
    registration_number: string;
    total: string;
    count: number;
  }>[] = [
    { field: 'registration_number', header: 'Vehicle', flex: 2 },
    { field: 'count', header: 'Entries', numeric: true, minWidth: 90 },
    {
      field: 'total',
      header: 'Spent',
      numeric: true,
      minWidth: 130,
      valueFormatter: (v) => formatCurrencyInr(v),
    },
  ];

  private searchTimer: ReturnType<typeof setTimeout> | null = null;

  ngOnInit(): void {
    this.reload();
    this.categoryService.listCategories().subscribe({ next: (list) => this.categories.set(list) });
    if (this.has('vehicles:read')) {
      this.deliveryService.listVehicles(0, 200).subscribe({
        next: (page) => this.vehicles.set(page.items),
      });
    }
  }

  protected money(value: unknown): string {
    return formatCurrencyInr(value);
  }

  protected periodLabel(): string {
    const { from, to } = this.range();
    if (!from) return '';
    return to
      ? `${formatReportDate(from)} to ${formatReportDate(to)}`
      : `Since ${formatReportDate(from)}`;
  }

  protected paymentsCaption(count: number): string {
    return `${count} ${count === 1 ? 'payment' : 'payments'} to vendors`;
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
    this.expenseService
      .listExpenses({
        limit: PAGE_LIMIT,
        search: this.searchText().trim(),
        categoryId: this.categoryId(),
        vehicleId: this.vehicleId(),
        mode: this.mode(),
        dateFrom: this.range().from,
        dateTo: this.range().to,
        includeVoided: this.includeVoided(),
      })
      .subscribe({
        next: (page) => {
          this.entries.set(page.items);
          this.total.set(page.total);
          if (!this.filtered() && page.total > 0) this.everHadEntries.set(true);
          this.loading.set(false);
        },
        error: (error: unknown) => {
          this.loadError.set(errorMessageFor(error));
          this.loading.set(false);
        },
      });
    this.loadSummary();
  }

  /** The summary covers the chosen dates, up to a year; a longer or open period shows none. */
  private loadSummary(): void {
    const from = this.range().from;
    const to = this.range().to ?? (toIsoDate(new Date()) as string);
    if (!from || daysBetween(from, to) >= MAX_SUMMARY_DAYS) {
      this.summary.set(null);
      return;
    }
    this.expenseService.summary(from, to).subscribe({
      next: (summary) => this.summary.set(summary),
      error: () => this.summary.set(null),
    });
  }

  protected open(row: ExpenseRow): void {
    if (row.source === 'vendor_payment') {
      void this.router.navigate(['/purchases'], { queryParams: { bill: row.vendor_bill_id } });
      return;
    }
    this.expenseService.getExpense(row.id).subscribe({
      next: (expense) => {
        this.selected.set(expense);
        this.detailOpen.set(true);
      },
    });
  }

  protected openAdd(): void {
    this.editing.set(null);
    this.formOpen.set(true);
  }

  protected openEdit(expense: ExpenseResponse): void {
    this.detailOpen.set(false);
    this.editing.set(expense);
    this.formOpen.set(true);
  }

  private openEditFor(expenseId: string): void {
    this.expenseService.getExpense(expenseId).subscribe({ next: (e) => this.openEdit(e) });
  }

  private openVoidFor(expenseId: string): void {
    this.expenseService.getExpense(expenseId).subscribe({
      next: (expense) => {
        this.selected.set(expense);
        this.voidOpen.set(true);
      },
    });
  }

  protected onChanged(expense: ExpenseResponse): void {
    this.selected.set(expense);
    this.detailOpen.set(false);
    this.reload();
  }
}
