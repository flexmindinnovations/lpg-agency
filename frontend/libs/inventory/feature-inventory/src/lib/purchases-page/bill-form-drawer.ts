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
import { toSignal } from '@angular/core/rxjs-interop';
import { FormArray, NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ButtonDirective } from 'primeng/button';
import { DatePicker } from 'primeng/datepicker';
import { Drawer } from 'primeng/drawer';
import { InputNumber } from 'primeng/inputnumber';
import { InputText } from 'primeng/inputtext';
import { Select } from 'primeng/select';
import { Textarea } from 'primeng/textarea';
import {
  NotifyService,
  VendorBillService,
  type CylinderTypeResponse,
  type VendorBillResponse,
  type VendorResponse,
} from '@lpg/shared/data-access';
import {
  CardActionsDirective,
  DetailItemComponent,
  DetailListComponent,
  DrawerA11yDirective,
  FormFieldComponent,
  SectionCardComponent,
  formatCurrencyInr,
} from '@lpg/shared/ui';
import { DATE_INPUT_FORMAT, DATE_INPUT_PLACEHOLDER, notBlank, toIsoDate } from '@lpg/shared/util';
import { billTotals, paiseToRupees, parseScaled, roundOffToRupee } from './bill-math';

const RATE_MESSAGE = 'Enter the rate in rupees, up to 4 decimals.';

/** "2026-12-01" → that calendar day at local midnight (no UTC shift). */
function fromIso(value: string | null | undefined): Date | null {
  if (!value) return null;
  const [y, m, d] = value.split('-').map(Number);
  return y && m && d ? new Date(y, m - 1, d) : null;
}

/**
 * Record a vendor bill, or rewrite one nobody has received stock or paid
 * against yet (feature 85). The lines table shows each line's amount and the
 * bill's totals as you type, worked the way the server will work them.
 */
@Component({
  selector: 'lpg-bill-form-drawer',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    RouterLink,
    ButtonDirective,
    DatePicker,
    Drawer,
    DrawerA11yDirective,
    InputNumber,
    InputText,
    Select,
    Textarea,
    FormFieldComponent,
    SectionCardComponent,
    CardActionsDirective,
    DetailItemComponent,
    DetailListComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <p-drawer
      [visible]="visible()"
      (visibleChange)="visible.set($event)"
      position="right"
      [modal]="true"
      [closeOnEscape]="true"
      [header]="bill() ? 'Edit bill ' + bill()!.bill_number : 'Record a vendor bill'"
      styleClass="w-full"
      [style]="{ width: '100%', maxWidth: 'var(--drawer-width-wide)' }"
    >
      <ng-template #content>
        @if (vendors().length === 0 || cylinderTypes().length === 0) {
          <div class="empty-state">
            <i class="pi pi-info-circle empty-state__icon"></i>
            @if (vendors().length === 0) {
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
          </div>
        } @else {
          <form
            id="billForm"
            [formGroup]="form"
            (ngSubmit)="submit()"
            novalidate
            class="dialog-form"
          >
            <div class="dialog-form__fields">
              <lpg-section-card heading="Bill">
                <lpg-form-field
                  label="Vendor"
                  for="bill-vendor"
                  [control]="form.controls.vendorId"
                  [messages]="{ required: 'Choose the vendor who sent the bill.' }"
                >
                  <p-select
                    [filter]="true"
                    [resetFilterOnHide]="true"
                    inputId="bill-vendor"
                    formControlName="vendorId"
                    [options]="vendors()"
                    optionLabel="name"
                    optionValue="id"
                    appendTo="body"
                    [fluid]="true"
                  />
                </lpg-form-field>
                <lpg-form-field
                  label="Bill number"
                  for="bill-number"
                  [control]="form.controls.billNumber"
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
                  [control]="form.controls.billDate"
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
                <lpg-form-field label="Due date" for="bill-due">
                  <p-datepicker
                    inputId="bill-due"
                    formControlName="dueDate"
                    [dateFormat]="dateFormat"
                    [placeholder]="datePlaceholder"
                    [minDate]="form.controls.billDate.value"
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
              </lpg-section-card>

              <lpg-section-card heading="Cylinders billed">
                <ng-template lpgCardActions>
                  <button
                    pButton
                    type="button"
                    size="small"
                    severity="secondary"
                    (click)="addLine()"
                  >
                    <i class="pi pi-plus"></i><span>Add line</span>
                  </button>
                </ng-template>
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
              </lpg-section-card>

              <lpg-section-card heading="Totals">
                <lpg-form-field
                  label="Round-off (₹)"
                  for="bill-round-off"
                  [control]="form.controls.roundOff"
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
                <lpg-detail-list>
                  <lpg-detail-item label="Taxable value">{{
                    money(totals().subTotalPaise)
                  }}</lpg-detail-item>
                  <lpg-detail-item label="GST">{{ money(totals().taxTotalPaise) }}</lpg-detail-item>
                  <lpg-detail-item label="Bill total">{{
                    money(totals().totalPaise)
                  }}</lpg-detail-item>
                </lpg-detail-list>
                <lpg-form-field label="Notes" for="bill-notes">
                  <textarea
                    pTextarea
                    id="bill-notes"
                    rows="2"
                    formControlName="notes"
                    [fluid]="true"
                  ></textarea>
                </lpg-form-field>
              </lpg-section-card>
            </div>
            <div class="modal-actions">
              <button pButton type="button" severity="secondary" (click)="visible.set(false)">
                Cancel
              </button>
              <button pButton type="submit" [disabled]="submitting()">
                @if (submitting()) {
                  <i class="pi pi-spin pi-spinner"></i>
                }
                {{ bill() ? 'Save changes' : 'Record bill' }}
              </button>
            </div>
          </form>
        }
      </ng-template>
    </p-drawer>
  `,
  styles: [
    `
      .bill-line {
        display: grid;
        grid-template-columns: minmax(0, 2fr) minmax(0, 1fr) minmax(0, 1fr) auto auto;
        gap: var(--space-3);
        align-items: start;
        padding-block: var(--space-3);
        border-block-end: 1px solid var(--border-subtle);
      }
      .bill-line:last-child {
        border-block-end: 0;
      }
      .bill-line__figures {
        display: flex;
        flex-direction: column;
        align-items: flex-end;
        gap: var(--space-1);
        padding-block-start: var(--space-6);
        min-inline-size: 7rem;
      }
      .bill-line__gst {
        color: var(--text-secondary);
        font-size: var(--font-size-sm);
      }
      .bill-line__remove {
        margin-block-start: var(--space-6);
      }
      .bill-round-off {
        display: flex;
        align-items: center;
        gap: var(--space-2);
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
export class BillFormDrawer {
  private readonly formBuilder = inject(NonNullableFormBuilder);
  private readonly billService = inject(VendorBillService);
  private readonly notify = inject(NotifyService);

  readonly visible = model(false);
  /** The bill being rewritten, or `null` to record a new one. */
  readonly bill = input<VendorBillResponse | null>(null);
  readonly vendors = input<VendorResponse[]>([]);
  readonly cylinderTypes = input<CylinderTypeResponse[]>([]);
  readonly saved = output<VendorBillResponse>();

  protected readonly dateFormat = DATE_INPUT_FORMAT;
  protected readonly datePlaceholder = DATE_INPUT_PLACEHOLDER;
  protected readonly rateMessage = RATE_MESSAGE;
  protected readonly today = new Date();
  protected readonly submitting = signal(false);

  protected readonly form = this.formBuilder.group({
    vendorId: ['', [Validators.required]],
    billNumber: ['', [Validators.required, notBlank]],
    billDate: [null as Date | null, [Validators.required]],
    dueDate: [null as Date | null],
    terms: [''],
    notes: [''],
    roundOff: ['0.00', [Validators.pattern(/^-?\d+(\.\d{1,2})?$/), roundOffInRange]],
    lines: this.formBuilder.array([this.newLine()]),
  });

  protected get lines(): FormArray<ReturnType<BillFormDrawer['newLine']>> {
    return this.form.controls.lines;
  }

  private readonly formValue = toSignal(this.form.valueChanges, {
    initialValue: this.form.getRawValue(),
  });

  protected readonly totals = computed(() => {
    const value = this.formValue();
    const typeById = new Map(this.cylinderTypes().map((t) => [t.id, t]));
    return billTotals(
      (value.lines ?? []).map((line) => ({
        quantity: line?.quantity ?? null,
        rate: line?.rate,
        gstRatePercent: typeById.get(line?.cylinderTypeId ?? '')?.gst_rate_percent,
      })),
      value.roundOff,
    );
  });

  constructor() {
    // Each time the drawer opens, start from the bill being rewritten or a blank form.
    effect(() => {
      if (this.visible()) {
        this.reset(this.bill());
      }
    });
  }

  protected money(paise: number): string {
    return formatCurrencyInr(paiseToRupees(paise));
  }

  protected gstLabel(cylinderTypeId: string): string {
    const rate = this.cylinderTypes().find((t) => t.id === cylinderTypeId)?.gst_rate_percent;
    return rate ? `${Number(rate)}%` : '—';
  }

  protected addLine(): void {
    this.lines.push(this.newLine());
  }

  protected removeLine(index: number): void {
    this.lines.removeAt(index);
  }

  protected roundToRupee(): void {
    const { subTotalPaise, taxTotalPaise } = this.totals();
    this.form.controls.roundOff.setValue(roundOffToRupee(subTotalPaise, taxTotalPaise));
  }

  protected submit(): void {
    if (this.submitting()) return;
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const value = this.form.getRawValue();
    const body = {
      vendor_id: value.vendorId,
      bill_number: value.billNumber.trim(),
      bill_date: toIsoDate(value.billDate) as string,
      due_date: toIsoDate(value.dueDate),
      terms: value.terms.trim() || null,
      notes: value.notes.trim() || null,
      round_off: value.roundOff || '0.00',
      lines: value.lines.map((line) => ({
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
      next: (bill) => {
        this.submitting.set(false);
        this.notify.success(`Bill ${bill.bill_number} ${editing ? 'updated' : 'recorded'}.`);
        this.visible.set(false);
        this.saved.emit(bill);
      },
      error: () => this.submitting.set(false),
    });
  }

  private newLine() {
    return this.formBuilder.group({
      cylinderTypeId: ['', [Validators.required]],
      quantity: [
        null as number | null,
        [Validators.required, Validators.min(1), Validators.max(100000)],
      ],
      rate: ['', [Validators.required, Validators.pattern(/^\d+(\.\d{1,4})?$/)]],
    });
  }

  private reset(bill: VendorBillResponse | null): void {
    this.lines.clear();
    if (bill) {
      for (const line of bill.lines) {
        const group = this.newLine();
        group.setValue({
          cylinderTypeId: line.cylinder_type_id,
          quantity: line.quantity,
          rate: line.rate,
        });
        this.lines.push(group);
      }
    } else {
      this.lines.push(this.newLine());
    }
    this.form.patchValue({
      vendorId: bill?.vendor_id ?? '',
      billNumber: bill?.bill_number ?? '',
      billDate: fromIso(bill?.bill_date),
      dueDate: fromIso(bill?.due_date),
      terms: bill?.terms ?? '',
      notes: bill?.notes ?? '',
      roundOff: bill?.round_off ?? '0.00',
    });
    this.form.markAsPristine();
    this.form.markAsUntouched();
  }
}

function roundOffInRange(control: { value: unknown }): { roundOff: true } | null {
  const scaled = parseScaled(control.value, 2, true);
  return scaled !== null && (scaled > 100n || scaled < -100n) ? { roundOff: true } : null;
}
