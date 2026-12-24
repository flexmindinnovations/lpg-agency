import {
  ChangeDetectionStrategy,
  Component,
  effect,
  inject,
  model,
  signal,
  viewChild,
} from '@angular/core';
import { Drawer } from 'primeng/drawer';
import {
  VendorBillService,
  errorMessageFor,
  type InputGstMonthResponse,
  type InputGstSummaryResponse,
} from '@lpg/shared/data-access';
import {
  DateRangeFilterComponent,
  DetailItemComponent,
  DetailListComponent,
  DrawerA11yDirective,
  ExportButtonComponent,
  SectionCardComponent,
  formatCurrencyInr,
  type DateRangeValue,
} from '@lpg/shared/ui';
import { DataGridComponent, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import { toIsoDate } from '@lpg/shared/util';

/** The financial year (1 April to 31 March) that today falls in, as API dates. */
export function currentFinancialYear(today: Date = new Date()): DateRangeValue {
  const startYear = today.getMonth() >= 3 ? today.getFullYear() : today.getFullYear() - 1;
  return {
    from: toIsoDate(new Date(startYear, 3, 1)),
    to: toIsoDate(new Date(startYear + 1, 2, 31)),
  };
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** "2026-12-01" → "Dec 2026". */
export function monthLabel(value: unknown): string {
  const [year, month] = String(value).split('-').map(Number);
  return year && month ? `${MONTHS[month - 1]} ${year}` : String(value);
}

/**
 * The GST the agency has paid on its vendor bills, month by month (feature 85),
 * for the accountant's return. Cancelled bills are left out by the server.
 */
@Component({
  selector: 'lpg-input-gst-drawer',
  standalone: true,
  imports: [
    Drawer,
    DrawerA11yDirective,
    DataGridComponent,
    DateRangeFilterComponent,
    DetailItemComponent,
    DetailListComponent,
    ExportButtonComponent,
    SectionCardComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <p-drawer
      [visible]="visible()"
      (visibleChange)="visible.set($event)"
      position="right"
      [modal]="true"
      [closeOnEscape]="true"
      header="Input GST on vendor bills"
      styleClass="w-full"
      [style]="{ width: '100%', maxWidth: 'var(--drawer-width-wide)' }"
    >
      <ng-template #content>
        <div class="data-toolbar">
          <div class="data-toolbar__filters">
            <lpg-date-range-filter
              ariaLabel="Bill dates"
              [from]="range().from"
              [to]="range().to"
              [clearable]="false"
              [showOnFocus]="false"
              (rangeChange)="onRange($event)"
            />
            <span class="data-toolbar__spacer"></span>
            <lpg-export-button (export)="grid()?.exportCsv('input-gst')" />
          </div>
        </div>
        @if (summary(); as s) {
          <lpg-section-card heading="Total for these dates">
            <lpg-detail-list>
              <lpg-detail-item label="Taxable value">{{ money(s.taxable_value) }}</lpg-detail-item>
              <lpg-detail-item label="GST paid">{{ money(s.tax_total) }}</lpg-detail-item>
            </lpg-detail-list>
          </lpg-section-card>
        }
        <lpg-section-card heading="By month">
          <lpg-data-grid
            [rows]="months()"
            [columns]="columns"
            [loading]="loading()"
            [error]="loadError()"
            [autoHeight]="true"
            [pageSize]="0"
            (retry)="load()"
            emptyTitle="No bills in these dates"
            emptyMessage="GST appears here once a vendor bill is recorded in the range."
            ariaLabel="Input GST by month"
          />
        </lpg-section-card>
      </ng-template>
    </p-drawer>
  `,
})
export class InputGstDrawer {
  private readonly billService = inject(VendorBillService);
  protected readonly grid = viewChild(DataGridComponent);

  readonly visible = model(false);
  protected readonly range = signal<DateRangeValue>(currentFinancialYear());
  protected readonly summary = signal<InputGstSummaryResponse | null>(null);
  protected readonly months = signal<InputGstMonthResponse[]>([]);
  protected readonly loading = signal(false);
  protected readonly loadError = signal<string | null>(null);

  protected readonly columns: DataGridColumn<InputGstMonthResponse>[] = [
    { field: 'month', header: 'Month', sortable: true, valueFormatter: (v) => monthLabel(v) },
    ...(['taxable_value', 'cgst', 'sgst', 'igst', 'tax_total'] as const).map((field) => ({
      field,
      header: {
        taxable_value: 'Taxable value',
        cgst: 'CGST',
        sgst: 'SGST',
        igst: 'IGST',
        tax_total: 'Total GST',
      }[field],
      numeric: true,
      minWidth: field === 'taxable_value' ? 130 : field === 'tax_total' ? 120 : 105,
      valueFormatter: (v: unknown) => formatCurrencyInr(v),
    })),
  ];

  constructor() {
    effect(() => {
      if (this.visible()) {
        this.load();
      }
    });
  }

  protected money(value: unknown): string {
    return formatCurrencyInr(value);
  }

  protected onRange(range: DateRangeValue): void {
    // A range with an end missing is half-picked: wait for the other end.
    if (!range.from || !range.to) return;
    this.range.set(range);
    this.load();
  }

  protected load(): void {
    const { from, to } = this.range();
    if (!from || !to) return;
    this.loading.set(true);
    this.loadError.set(null);
    this.billService.inputGst(from, to).subscribe({
      next: (summary) => {
        this.summary.set(summary);
        this.months.set(summary.items);
        this.loading.set(false);
      },
      error: (error: unknown) => {
        this.loadError.set(errorMessageFor(error));
        this.loading.set(false);
      },
    });
  }
}
