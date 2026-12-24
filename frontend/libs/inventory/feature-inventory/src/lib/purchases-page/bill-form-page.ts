import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnInit,
  computed,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormArray, NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { forkJoin, of } from 'rxjs';
import { ButtonDirective } from 'primeng/button';
import { DatePicker } from 'primeng/datepicker';
import { InputNumber } from 'primeng/inputnumber';
import { InputText } from 'primeng/inputtext';
import { Select } from 'primeng/select';
import { Textarea } from 'primeng/textarea';
import {
  AdminCylinderTypeService,
  NotifyService,
  VendorBillService,
  VendorService,
  errorMessageFor,
  type CylinderTypeResponse,
  type VendorBillResponse,
  type VendorResponse,
} from '@lpg/shared/data-access';
import {
  CardActionsDirective,
  DetailItemComponent,
  DetailListComponent,
  FormFieldComponent,
  HeaderTitlePortalDirective,
  PageHeaderComponent,
  SectionCardComponent,
  StepFormComponent,
  formatCurrencyInr,
  formatReportDate,
  validateForSubmit,
  type HasUnsavedChanges,
  type StepDefinition,
} from '@lpg/shared/ui';
import { DataGridComponent, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import { DATE_INPUT_FORMAT, DATE_INPUT_PLACEHOLDER, notBlank, toIsoDate } from '@lpg/shared/util';
import { billTotals, paiseToRupees, parseScaled, roundOffToRupee } from './bill-math';
import { isBillUntouched } from './bill-state';

const RATE_MESSAGE = 'Enter the rate in rupees, up to 4 decimals.';

const STEPS: readonly StepDefinition[] = [
  { title: 'Bill details', description: 'The vendor and what is printed at the top of the bill.' },
  {
    title: 'Cylinders billed',
    description: 'One line for each cylinder size on the bill. Amounts are worked out as you type.',
  },
  { title: 'Review', description: 'Check the bill and its totals before recording it.' },
];

/** The step groups of the form, by step number; the Review step holds the round-off. */
const STEP_GROUPS = ['details', 'cylinders', 'totals'] as const;

/** "2026-12-01" → that calendar day at local midnight (no UTC shift). */
function fromIso(value: string | null | undefined): Date | null {
  if (!value) return null;
  const [y, m, d] = value.split('-').map(Number);
  return y && m && d ? new Date(y, m - 1, d) : null;
}

function roundOffInRange(control: { value: unknown }): { roundOff: true } | null {
  const scaled = parseScaled(control.value, 2, true);
  return scaled !== null && (scaled > 100n || scaled < -100n) ? { roundOff: true } : null;
}

interface ReviewLine {
  description: string;
  quantity: number;
  rate: string;
  gst: string;
  amount: string;
}

/**
 * Record a vendor bill, or rewrite one nobody has received stock or paid
 * against yet, as a page of steps (features 85 and 86) at `/purchases/new` and
 * `/purchases/:id/edit`. Line amounts and the bill's totals show as you type,
 * worked the way the server will work them.
 */
@Component({
  selector: 'lpg-bill-form-page',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    RouterLink,
    ButtonDirective,
    DatePicker,
    InputNumber,
    InputText,
    Select,
    Textarea,
    FormFieldComponent,
    HeaderTitlePortalDirective,
    PageHeaderComponent,
    SectionCardComponent,
    CardActionsDirective,
    DetailItemComponent,
    DetailListComponent,
    DataGridComponent,
    StepFormComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="page-header">
      <ng-template lpgHeaderTitlePortal>
        <lpg-page-header [title]="title()" [subtitle]="subtitle()" />
      </ng-template>
    </div>

    @if (loading()) {
      <p class="page-lede" role="status">Loading…</p>
    } @else if (loadError(); as message) {
      <div class="empty-state">
        <i class="pi pi-exclamation-circle empty-state__icon"></i>
        <p class="empty-state__title">This bill cannot be opened for changes</p>
        <p class="empty-state__description">{{ message }}</p>
        <button pButton type="button" class="mt-4" (click)="leave()">
          <i class="pi pi-arrow-left"></i><span>Back to purchases</span>
        </button>
      </div>
    } @else if (vendorOptions().length === 0 || cylinderTypes().length === 0) {
      <div class="empty-state">
        <i class="pi pi-info-circle empty-state__icon"></i>
        @if (vendorOptions().length === 0) {
          <p class="empty-state__title">There are no active vendors</p>
          <p class="empty-state__description">
            A bill is recorded against a vendor. An admin adds vendors on the
            <a routerLink="/vendors">Vendors</a> page.
          </p>
        } @else {
          <p class="empty-state__title">There are no cylinder sizes yet</p>
          <p class="empty-state__description">
            A bill line names a cylinder size your agency already has. An admin adds sizes under
            Cylinders &amp; Prices. A size on a vendor's bill that is not listed there cannot be
            recorded until it is added.
          </p>
        }
        <button pButton type="button" class="mt-4" (click)="leave()">
          <i class="pi pi-arrow-left"></i><span>Back to purchases</span>
        </button>
      </div>
    } @else {
      <lpg-step-form
        [steps]="steps"
        [(step)]="step"
        [beforeNext]="stepIsValid"
        [saving]="submitting()"
        [saveLabel]="bill() ? 'Save changes' : 'Record bill'"
        (save)="save()"
        (cancelled)="leave()"
      >
        @switch (step()) {
          @case (1) {
            <div [formGroup]="form.controls.details" class="step-fields">
              <lpg-form-field
                label="Vendor"
                for="bill-vendor"
                [control]="form.controls.details.controls.vendorId"
                [messages]="{ required: 'Choose the vendor who sent the bill.' }"
              >
                <p-select
                  [filter]="true"
                  [resetFilterOnHide]="true"
                  inputId="bill-vendor"
                  formControlName="vendorId"
                  [options]="vendorOptions()"
                  optionLabel="name"
                  optionValue="id"
                  appendTo="body"
                  [fluid]="true"
                />
              </lpg-form-field>
              <div class="step-fields__row">
                <lpg-form-field
                  label="Bill number"
                  for="bill-number"
                  [control]="form.controls.details.controls.billNumber"
                  [messages]="{ required: 'Enter the number printed on the bill.' }"
                >
                  <input
                    pInputText
                    id="bill-number"
                    type="text"
                    formControlName="billNumber"
                    [fluid]="true"
                  />
                </lpg-form-field>
                <lpg-form-field
                  label="Bill date"
                  for="bill-date"
                  [control]="form.controls.details.controls.billDate"
                  [messages]="{ required: 'Choose the date on the bill.' }"
                >
                  <p-datepicker
                    inputId="bill-date"
                    formControlName="billDate"
                    [dateFormat]="dateFormat"
                    [placeholder]="datePlaceholder"
                    [maxDate]="today"
                    [showIcon]="true"
                    iconDisplay="input"
                    appendTo="body"
                    [fluid]="true"
                  />
                </lpg-form-field>
              </div>
              <div class="step-fields__row">
                <lpg-form-field label="Due date" for="bill-due">
                  <p-datepicker
                    inputId="bill-due"
                    formControlName="dueDate"
                    [dateFormat]="dateFormat"
                    [placeholder]="datePlaceholder"
                    [minDate]="form.controls.details.controls.billDate.value"
                    [showIcon]="true"
                    iconDisplay="input"
                    appendTo="body"
                    [fluid]="true"
                  />
                </lpg-form-field>
                <lpg-form-field label="Terms" for="bill-terms">
                  <input
                    pInputText
                    id="bill-terms"
                    type="text"
                    formControlName="terms"
                    placeholder="e.g. CASH or NET15"
                    [fluid]="true"
                  />
                </lpg-form-field>
              </div>
              <lpg-form-field label="Notes" for="bill-notes">
                <textarea
                  pTextarea
                  id="bill-notes"
                  rows="2"
                  formControlName="notes"
                  [fluid]="true"
                ></textarea>
              </lpg-form-field>
            </div>
          }
          @case (2) {
            <lpg-section-card heading="Cylinders billed">
              <ng-template lpgCardActions>
                <button pButton type="button" size="small" severity="secondary" (click)="addLine()">
                  <i class="pi pi-plus"></i><span>Add line</span>
                </button>
              </ng-template>
              <div [formGroup]="form.controls.cylinders">
                <div formArrayName="lines" class="bill-lines">
                  @for (line of lines.controls; track line; let i = $index) {
                    <div class="bill-line" [formGroupName]="i">
                      <lpg-form-field
                        label="Cylinder size"
                        [for]="'line-type-' + i"
                        [control]="line.controls.cylinderTypeId"
                        [messages]="{ required: 'Choose the cylinder size.' }"
                      >
                        <p-select
                          [filter]="true"
                          [resetFilterOnHide]="true"
                          [inputId]="'line-type-' + i"
                          formControlName="cylinderTypeId"
                          [options]="cylinderTypes()"
                          optionLabel="name"
                          optionValue="id"
                          appendTo="body"
                          [fluid]="true"
                        />
                      </lpg-form-field>
                      <lpg-form-field
                        label="Quantity"
                        [for]="'line-qty-' + i"
                        [control]="line.controls.quantity"
                        [messages]="{
                          required: 'Enter how many.',
                          min: 'At least 1.',
                          max: 'At most 100,000.',
                        }"
                      >
                        <p-inputnumber
                          [inputId]="'line-qty-' + i"
                          formControlName="quantity"
                          [min]="1"
                          [max]="100000"
                          [fluid]="true"
                        />
                      </lpg-form-field>
                      <lpg-form-field
                        label="Rate (₹ each)"
                        [for]="'line-rate-' + i"
                        [control]="line.controls.rate"
                        [messages]="{ required: 'Enter the rate.', pattern: rateMessage }"
                      >
                        <input
                          pInputText
                          [id]="'line-rate-' + i"
                          type="text"
                          inputmode="decimal"
                          formControlName="rate"
                          [fluid]="true"
                        />
                      </lpg-form-field>
                      <div class="bill-line__figures">
                        <span class="bill-line__gst"
                          >GST {{ gstLabel(line.controls.cylinderTypeId.value) }}</span
                        >
                        <strong>{{ money(totals().lines[i]?.amountPaise ?? 0) }}</strong>
                      </div>
                      @if (lines.length > 1) {
                        <button
                          pButton
                          type="button"
                          class="bill-line__remove"
                          severity="danger"
                          [text]="true"
                          [attr.aria-label]="'Remove line ' + (i + 1)"
                          (click)="removeLine(i)"
                        >
                          <i class="pi pi-trash"></i>
                        </button>
                      }
                    </div>
                  }
                </div>
              </div>
            </lpg-section-card>
            <p class="page-lede" role="status">
              Bill total so far: <strong>{{ money(totals().totalPaise) }}</strong>
            </p>
          }
          @default {
            <lpg-section-card heading="Bill">
              <button headerActions pButton type="button" size="small" text (click)="editStep(1)">
                <i class="pi pi-pencil"></i><span>Edit</span>
              </button>
              <lpg-detail-list>
                <lpg-detail-item label="Vendor">{{ vendorName() }}</lpg-detail-item>
                <lpg-detail-item label="Bill number">{{ details().billNumber }}</lpg-detail-item>
                <lpg-detail-item label="Bill date">{{
                  dateText(details().billDate)
                }}</lpg-detail-item>
                <lpg-detail-item label="Due date">{{
                  dateText(details().dueDate)
                }}</lpg-detail-item>
                <lpg-detail-item label="Terms">{{ details().terms || '—' }}</lpg-detail-item>
                <lpg-detail-item label="Notes">{{ details().notes || '—' }}</lpg-detail-item>
              </lpg-detail-list>
            </lpg-section-card>

            <lpg-section-card heading="Cylinders billed">
              <button headerActions pButton type="button" size="small" text (click)="editStep(2)">
                <i class="pi pi-pencil"></i><span>Edit</span>
              </button>
              <lpg-data-grid
                [rows]="reviewLines()"
                [columns]="reviewColumns"
                [autoHeight]="true"
                [pageSize]="0"
                ariaLabel="Cylinders on the bill"
              />
            </lpg-section-card>

            <lpg-section-card heading="Totals">
              <div [formGroup]="form.controls.totals">
                <lpg-form-field
                  label="Round-off (₹)"
                  for="bill-round-off"
                  [control]="form.controls.totals.controls.roundOff"
                  [messages]="{
                    pattern: 'Enter the round-off like 0.38 or -0.20.',
                    roundOff: 'The round-off can be at most 1.00 either way.',
                  }"
                  hint="What the printed bill adds or takes off to reach a whole rupee."
                >
                  <div class="bill-round-off">
                    <input
                      pInputText
                      id="bill-round-off"
                      type="text"
                      inputmode="decimal"
                      formControlName="roundOff"
                    />
                    <button
                      pButton
                      type="button"
                      size="small"
                      severity="secondary"
                      (click)="roundToRupee()"
                    >
                      Round to rupee
                    </button>
                  </div>
                </lpg-form-field>
              </div>
              <lpg-detail-list>
                <lpg-detail-item label="Taxable value">{{
                  money(totals().subTotalPaise)
                }}</lpg-detail-item>
                <lpg-detail-item label="GST">{{ money(totals().taxTotalPaise) }}</lpg-detail-item>
                <lpg-detail-item label="Bill total">{{
                  money(totals().totalPaise)
                }}</lpg-detail-item>
              </lpg-detail-list>
            </lpg-section-card>
          }
        }
      </lpg-step-form>
    }
  `,
  styles: [
    `
      :host {
        display: block;
      }
      .step-fields {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-md);
      }
      .step-fields__row {
        display: flex;
        flex-wrap: wrap;
        gap: var(--spacing-md);
      }
      .step-fields__row > lpg-form-field {
        flex: 1 1 14rem;
        min-inline-size: 0;
      }
      .bill-line {
        display: grid;
        grid-template-columns: minmax(0, 2fr) minmax(0, 1fr) minmax(0, 1fr) auto auto;
        gap: var(--spacing-md);
        align-items: start;
        padding-block: var(--spacing-md);
        border-block-end: var(--border-width) solid var(--color-border-default);
      }
      .bill-line:first-child {
        padding-block-start: 0;
      }
      .bill-line:last-child {
        border-block-end: 0;
        padding-block-end: 0;
      }
      .bill-line__figures {
        display: flex;
        flex-direction: column;
        align-items: flex-end;
        gap: var(--spacing-xs);
        padding-block-start: var(--spacing-xl);
        min-inline-size: 7rem;
      }
      .bill-line__gst {
        color: var(--color-text-secondary);
        font-size: var(--typography-body-small-font-size);
      }
      .bill-line__remove {
        margin-block-start: var(--spacing-xl);
      }
      .bill-round-off {
        display: flex;
        align-items: center;
        gap: var(--spacing-sm);
      }
      @media (max-width: 40rem) {
        .bill-line {
          grid-template-columns: 1fr;
        }
        .bill-line__figures {
          padding-block-start: 0;
          align-items: flex-start;
        }
        .bill-line__remove {
          margin-block-start: 0;
          justify-self: start;
        }
      }
    `,
  ],
})
export class BillFormPage implements OnInit, HasUnsavedChanges {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly fb = inject(NonNullableFormBuilder);
  private readonly billService = inject(VendorBillService);
  private readonly vendorService = inject(VendorService);
  private readonly cylinderTypeService = inject(AdminCylinderTypeService);
  private readonly notify = inject(NotifyService);
  private readonly stepForm = viewChild(StepFormComponent);

  protected readonly steps = STEPS;
  protected readonly dateFormat = DATE_INPUT_FORMAT;
  protected readonly datePlaceholder = DATE_INPUT_PLACEHOLDER;
  protected readonly rateMessage = RATE_MESSAGE;
  protected readonly today = new Date();

  protected readonly step = signal(1);
  protected readonly submitting = signal(false);
  protected readonly loading = signal(true);
  protected readonly loadError = signal<string | null>(null);
  protected readonly bill = signal<VendorBillResponse | null>(null);
  private readonly vendors = signal<VendorResponse[]>([]);
  protected readonly cylinderTypes = signal<CylinderTypeResponse[]>([]);
  private readonly billId = this.route.snapshot.paramMap.get('id');

  protected readonly form = this.fb.group({
    details: this.fb.group({
      vendorId: ['', [Validators.required]],
      billNumber: ['', [Validators.required, notBlank]],
      billDate: [null as Date | null, [Validators.required]],
      dueDate: [null as Date | null],
      terms: [''],
      notes: [''],
    }),
    cylinders: this.fb.group({ lines: this.fb.array([this.newLine()]) }),
    totals: this.fb.group({
      roundOff: ['0.00', [Validators.pattern(/^-?\d+(\.\d{1,2})?$/), roundOffInRange]],
    }),
  });

  protected get lines(): FormArray<ReturnType<BillFormPage['newLine']>> {
    return this.form.controls.cylinders.controls.lines;
  }

  private readonly formValue = toSignal(this.form.valueChanges, {
    initialValue: this.form.getRawValue(),
  });
  protected readonly details = computed(() => {
    this.formValue();
    return this.form.controls.details.getRawValue();
  });

  /** Active vendors, plus the bill's own vendor if it has been deactivated since. */
  protected readonly vendorOptions = computed(() => {
    const own = this.bill()?.vendor_id;
    return this.vendors().filter((v) => v.is_active || v.id === own);
  });
  protected readonly vendorName = computed(
    () => this.vendors().find((v) => v.id === this.details().vendorId)?.name ?? '—',
  );

  protected readonly title = computed(() =>
    this.billId ? 'Edit vendor bill' : 'Record a vendor bill',
  );
  protected readonly subtitle = computed(() =>
    this.billId
      ? `Bill ${this.bill()?.bill_number ?? ''}`.trim()
      : 'Enter the bill a vendor sent for cylinders.',
  );

  protected readonly totals = computed(() => {
    const value = this.formValue();
    const typeById = new Map(this.cylinderTypes().map((t) => [t.id, t]));
    return billTotals(
      (value.cylinders?.lines ?? []).map((line) => ({
        quantity: line?.quantity ?? null,
        rate: line?.rate,
        gstRatePercent: typeById.get(line?.cylinderTypeId ?? '')?.gst_rate_percent,
      })),
      value.totals?.roundOff,
    );
  });

  protected readonly reviewLines = computed<ReviewLine[]>(() => {
    const totals = this.totals();
    const types = new Map(this.cylinderTypes().map((t) => [t.id, t]));
    return this.lines.getRawValue().map((line, i) => ({
      description: types.get(line.cylinderTypeId)?.name ?? '—',
      quantity: line.quantity ?? 0,
      rate: line.rate,
      gst: this.gstLabel(line.cylinderTypeId),
      amount: this.money(totals.lines[i]?.amountPaise ?? 0),
    }));
  });

  protected readonly reviewColumns: DataGridColumn<ReviewLine>[] = [
    { field: 'description', header: 'Cylinder', flex: 2, minWidth: 150 },
    { field: 'quantity', header: 'Qty', numeric: true, width: 80 },
    { field: 'rate', header: 'Rate', numeric: true },
    { field: 'gst', header: 'GST', numeric: true, width: 80 },
    { field: 'amount', header: 'Amount', numeric: true },
  ];

  /** Checks one step's fields (marking them touched) before the user leaves it. */
  protected readonly stepIsValid = (step: number): boolean => {
    const group = this.groupFor(step);
    return group ? validateForSubmit(group, this.host.nativeElement) : true;
  };

  ngOnInit(): void {
    forkJoin({
      vendors: this.vendorService.listVendors(),
      types: this.cylinderTypeService.listCylinderTypes(),
      bill: this.billId ? this.billService.getBill(this.billId) : of(null),
    }).subscribe({
      next: ({ vendors, types, bill }) => {
        this.vendors.set(vendors);
        this.cylinderTypes.set(types.filter((t) => t.is_active));
        if (bill && !isBillUntouched(bill)) {
          this.loadError.set(
            bill.is_cancelled
              ? 'This bill is cancelled.'
              : 'Stock has been received or a payment made against this bill, so its contents can no longer change. Its due date, terms and notes can still be changed from the bill.',
          );
        } else if (bill) {
          this.bill.set(bill);
          this.fill(bill);
        }
        this.loading.set(false);
      },
      error: (error: unknown) => {
        this.loadError.set(errorMessageFor(error));
        this.loading.set(false);
      },
    });
  }

  hasUnsavedChanges(): boolean {
    return this.form.dirty;
  }

  protected money(paise: number): string {
    return formatCurrencyInr(paiseToRupees(paise));
  }

  protected dateText(date: Date | null): string {
    return date ? formatReportDate(toIsoDate(date) as string) : '—';
  }

  protected gstLabel(cylinderTypeId: string): string {
    const rate = this.cylinderTypes().find((t) => t.id === cylinderTypeId)?.gst_rate_percent;
    return rate ? `${Number(rate)}%` : '—';
  }

  protected addLine(): void {
    this.lines.push(this.newLine());
    this.lines.markAsDirty();
  }

  protected removeLine(index: number): void {
    this.lines.removeAt(index);
    this.lines.markAsDirty();
  }

  protected roundToRupee(): void {
    const { subTotalPaise, taxTotalPaise } = this.totals();
    this.form.controls.totals.controls.roundOff.setValue(
      roundOffToRupee(subTotalPaise, taxTotalPaise),
    );
    this.form.controls.totals.markAsDirty();
  }

  protected editStep(step: number): void {
    this.stepForm()?.goTo(step);
  }

  protected save(): void {
    if (this.submitting()) return;
    for (let step = 1; step <= STEP_GROUPS.length; step++) {
      if (!this.stepIsValid(step)) {
        this.editStep(step);
        return;
      }
    }

    const value = this.form.getRawValue();
    const body = {
      vendor_id: value.details.vendorId,
      bill_number: value.details.billNumber.trim(),
      bill_date: toIsoDate(value.details.billDate) as string,
      due_date: toIsoDate(value.details.dueDate),
      terms: value.details.terms.trim() || null,
      notes: value.details.notes.trim() || null,
      round_off: value.totals.roundOff || '0.00',
      lines: value.cylinders.lines.map((line) => ({
        cylinder_type_id: line.cylinderTypeId,
        quantity: line.quantity as number,
        rate: line.rate.trim(),
      })),
    };
    const editing = this.bill();
    const request = editing
      ? this.billService.updateBill(editing.id, body)
      : this.billService.recordBill(body);

    this.submitting.set(true);
    request.subscribe({
      next: (saved) => {
        this.submitting.set(false);
        this.notify.success(`Bill ${saved.bill_number} ${editing ? 'updated' : 'recorded'}.`);
        this.form.markAsPristine();
        // Show the bill, ready for the next step (receive stock, pay).
        void this.router.navigate(['/purchases'], { queryParams: { bill: saved.id } });
      },
      error: () => this.submitting.set(false),
    });
  }

  protected leave(): void {
    void this.router.navigate(['/purchases']);
  }

  private groupFor(step: number) {
    const key = STEP_GROUPS[step - 1];
    return key ? this.form.controls[key] : null;
  }

  private newLine() {
    return this.fb.group({
      cylinderTypeId: ['', [Validators.required]],
      quantity: [
        null as number | null,
        [Validators.required, Validators.min(1), Validators.max(100000)],
      ],
      rate: ['', [Validators.required, Validators.pattern(/^\d+(\.\d{1,4})?$/)]],
    });
  }

  private fill(bill: VendorBillResponse): void {
    this.lines.clear();
    for (const line of bill.lines) {
      const group = this.newLine();
      group.setValue({
        cylinderTypeId: line.cylinder_type_id,
        quantity: line.quantity,
        rate: line.rate,
      });
      this.lines.push(group);
    }
    this.form.patchValue({
      details: {
        vendorId: bill.vendor_id,
        billNumber: bill.bill_number,
        billDate: fromIso(bill.bill_date),
        dueDate: fromIso(bill.due_date),
        terms: bill.terms ?? '',
        notes: bill.notes ?? '',
      },
      totals: { roundOff: bill.round_off ?? '0.00' },
    });
    this.form.markAsPristine();
    this.form.markAsUntouched();
  }
}
