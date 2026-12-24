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
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { forkJoin, type Observable } from 'rxjs';
import { ButtonDirective } from 'primeng/button';
import { DatePicker } from 'primeng/datepicker';
import { Dialog } from 'primeng/dialog';
import { Drawer } from 'primeng/drawer';
import { InputNumber } from 'primeng/inputnumber';
import { InputText } from 'primeng/inputtext';
import { Select } from 'primeng/select';
import { Textarea } from 'primeng/textarea';
import {
  InventoryService,
  NotifyService,
  VendorBillService,
  type BillLineResponse,
  type BillPaymentResponse,
  type GoodsReceiptResponse,
  type VendorBillResponse,
  type WarehouseResponse,
} from '@lpg/shared/data-access';
import {
  CardActionsDirective,
  DetailItemComponent,
  DetailListComponent,
  DrawerA11yDirective,
  FormFieldComponent,
  SectionCardComponent,
  StatusChipCell,
  formatCurrencyInr,
  formatReportDate,
} from '@lpg/shared/ui';
import { DataGridComponent, rowActionsColumn, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import {
  DATE_INPUT_FORMAT,
  DATE_INPUT_PLACEHOLDER,
  PERMISSION_CHECKER,
  notBlank,
  toIsoDate,
} from '@lpg/shared/util';

export const PAYMENT_STATUS_LABELS = { unpaid: 'Unpaid', part_paid: 'Part paid', paid: 'Paid' };
export const PAYMENT_STATUS_SEVERITIES = {
  unpaid: 'danger',
  part_paid: 'warn',
  paid: 'success',
};
export const RECEIPT_STATUS_LABELS = {
  none: 'Not received',
  partial: 'Part received',
  complete: 'Received',
};
export const RECEIPT_STATUS_SEVERITIES = {
  none: 'secondary',
  partial: 'warn',
  complete: 'success',
};

const PAYMENT_MODES: { label: string; value: BillPaymentResponse['mode'] }[] = [
  { label: 'Cash', value: 'cash' },
  { label: 'Bank transfer', value: 'bank_transfer' },
  { label: 'UPI', value: 'upi' },
  { label: 'Cheque', value: 'cheque' },
];
const MODE_LABELS: Record<string, string> = Object.fromEntries(
  PAYMENT_MODES.map((m) => [m.value, m.label]),
);

type Dialogs = 'payment' | 'void' | 'cancel' | 'terms' | 'receive' | null;

function fromIso(value: string | null | undefined): Date | null {
  if (!value) return null;
  const [y, m, d] = value.split('-').map(Number);
  return y && m && d ? new Date(y, m - 1, d) : null;
}

/**
 * One vendor bill (feature 85): what it says, what has been received on each
 * line and paid against it, and the actions its state and the viewer's
 * permissions allow. Every action returns the whole bill, which this reports
 * to the page so the list stays right.
 */
@Component({
  selector: 'lpg-bill-drawer',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    ButtonDirective,
    DatePicker,
    Dialog,
    Drawer,
    DrawerA11yDirective,
    InputNumber,
    InputText,
    Select,
    Textarea,
    CardActionsDirective,
    DataGridComponent,
    DetailItemComponent,
    DetailListComponent,
    FormFieldComponent,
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
      [header]="'Bill ' + (bill()?.bill_number ?? '')"
      styleClass="w-full"
      [style]="{ width: '100%', maxWidth: 'var(--drawer-width-wide)' }"
    >
      <ng-template #content>
        @if (bill(); as b) {
          <div class="detail-view">
            <div class="detail-view__fields">
              <lpg-section-card heading="Bill">
                <lpg-detail-list>
                  <lpg-detail-item label="Vendor">{{ b.vendor_name }}</lpg-detail-item>
                  <lpg-detail-item label="Bill date">{{ date(b.bill_date) }}</lpg-detail-item>
                  <lpg-detail-item label="Due date">{{
                    b.due_date ? date(b.due_date) : '—'
                  }}</lpg-detail-item>
                  <lpg-detail-item label="Terms">{{ b.terms ?? '—' }}</lpg-detail-item>
                  <lpg-detail-item label="Payment">{{ paymentLabel(b) }}</lpg-detail-item>
                  <lpg-detail-item label="Stock">{{ receiptLabel(b) }}</lpg-detail-item>
                  @if (b.is_cancelled) {
                    <lpg-detail-item label="Cancelled">{{
                      b.cancel_reason || 'No reason given'
                    }}</lpg-detail-item>
                  }
                  @if (b.notes) {
                    <lpg-detail-item label="Notes">{{ b.notes }}</lpg-detail-item>
                  }
                </lpg-detail-list>
                @if (canManage() && !b.is_cancelled) {
                  <ng-template lpgCardActions>
                    <button
                      pButton
                      type="button"
                      size="small"
                      severity="secondary"
                      (click)="openTerms()"
                    >
                      Change terms
                    </button>
                  </ng-template>
                }
              </lpg-section-card>

              <lpg-section-card heading="Cylinders billed">
                <lpg-data-grid
                  [rows]="b.lines"
                  [columns]="lineColumns"
                  [autoHeight]="true"
                  [pageSize]="0"
                  ariaLabel="Cylinders on the bill"
                />
              </lpg-section-card>

              <lpg-section-card heading="Amount">
                <lpg-detail-list>
                  <lpg-detail-item label="Taxable value">{{ money(b.sub_total) }}</lpg-detail-item>
                  @if (b.inter_state) {
                    <lpg-detail-item label="IGST">{{ money(b.igst) }}</lpg-detail-item>
                  } @else {
                    <lpg-detail-item label="CGST">{{ money(b.cgst) }}</lpg-detail-item>
                    <lpg-detail-item label="SGST">{{ money(b.sgst) }}</lpg-detail-item>
                  }
                  <lpg-detail-item label="Round-off">{{ money(b.round_off) }}</lpg-detail-item>
                  <lpg-detail-item label="Bill total">{{ money(b.total) }}</lpg-detail-item>
                  <lpg-detail-item label="Paid">{{ money(b.paid_total) }}</lpg-detail-item>
                  <lpg-detail-item label="Balance due">{{ money(b.balance_due) }}</lpg-detail-item>
                </lpg-detail-list>
              </lpg-section-card>

              <lpg-section-card heading="Payments">
                @if (b.payments.length === 0) {
                  <p class="page-lede">No payment has been recorded against this bill.</p>
                } @else {
                  <lpg-data-grid
                    [rows]="b.payments"
                    [columns]="paymentColumns()"
                    [autoHeight]="true"
                    [pageSize]="0"
                    ariaLabel="Payments against the bill"
                  />
                }
              </lpg-section-card>

              @if (unlinked().length > 0) {
                <lpg-section-card heading="Receipts with no bill yet">
                  <p class="page-lede">
                    These were received from {{ b.vendor_name }} before a bill was recorded. Link a
                    receipt to put it against this bill.
                  </p>
                  <lpg-data-grid
                    [rows]="unlinked()"
                    [columns]="unlinkedColumns"
                    [autoHeight]="true"
                    [pageSize]="0"
                    ariaLabel="Receipts with no bill yet"
                  />
                </lpg-section-card>
              }
            </div>
            <div class="modal-actions">
              <button pButton type="button" severity="secondary" (click)="visible.set(false)">
                Close
              </button>
              @if (canCancel()) {
                <button
                  pButton
                  type="button"
                  severity="danger"
                  [outlined]="true"
                  (click)="open('cancel')"
                >
                  Cancel bill
                </button>
              }
              @if (canEdit()) {
                <button pButton type="button" severity="secondary" (click)="edit.emit(b)">
                  Edit
                </button>
              }
              @if (canReceive()) {
                <button pButton type="button" severity="secondary" (click)="openReceive()">
                  Receive stock
                </button>
              }
              @if (canPay()) {
                <button pButton type="button" (click)="openPayment()">Record payment</button>
              }
            </div>
          </div>
        }
      </ng-template>
    </p-drawer>

    <p-dialog
      [visible]="dialog() === 'payment'"
      (visibleChange)="!$event && close()"
      header="Record a payment"
      [modal]="true"
      [style]="{ width: '30rem', maxWidth: '95vw' }"
    >
      <form [formGroup]="paymentForm" (ngSubmit)="submitPayment()" novalidate class="dialog-form">
        <div class="dialog-form__fields">
          <lpg-form-field
            label="Amount (₹)"
            for="pay-amount"
            [control]="paymentForm.controls.amount"
            [messages]="{
              required: 'Enter the amount paid.',
              pattern: 'Enter an amount like 1500 or 1500.50.',
            }"
            [hint]="'Balance due ' + money(bill()?.balance_due)"
          >
            <input
              pInputText
              id="pay-amount"
              type="text"
              inputmode="decimal"
              formControlName="amount"
              [fluid]="true"
            />
          </lpg-form-field>
          <lpg-form-field
            label="Paid on"
            for="pay-date"
            [control]="paymentForm.controls.paidOn"
            [messages]="{ required: 'Choose the date.' }"
          >
            <p-datepicker
              inputId="pay-date"
              formControlName="paidOn"
              [dateFormat]="dateFormat"
              [placeholder]="datePlaceholder"
              [maxDate]="today"
              [showIcon]="true"
              iconDisplay="input"
              appendTo="body"
              [fluid]="true"
            />
          </lpg-form-field>
          <lpg-form-field label="Paid by" for="pay-mode" [control]="paymentForm.controls.mode">
            <p-select
              [filter]="true"
              [resetFilterOnHide]="true"
              inputId="pay-mode"
              formControlName="mode"
              [options]="modes"
              optionLabel="label"
              optionValue="value"
              appendTo="body"
              [fluid]="true"
            />
          </lpg-form-field>
          <lpg-form-field
            label="Reference"
            for="pay-ref"
            hint="UTR, cheque number or UPI reference."
          >
            <input pInputText id="pay-ref" type="text" formControlName="reference" [fluid]="true" />
          </lpg-form-field>
          <lpg-form-field label="Notes" for="pay-notes">
            <textarea
              pTextarea
              id="pay-notes"
              rows="2"
              formControlName="notes"
              [fluid]="true"
            ></textarea>
          </lpg-form-field>
        </div>
        <div class="modal-actions">
          <button pButton type="button" severity="secondary" (click)="close()">Cancel</button>
          <button pButton type="submit" [disabled]="busy()">Record payment</button>
        </div>
      </form>
    </p-dialog>

    <p-dialog
      [visible]="dialog() === 'void'"
      (visibleChange)="!$event && close()"
      header="Void this payment?"
      [modal]="true"
      [style]="{ width: '28rem', maxWidth: '95vw' }"
    >
      <form [formGroup]="reasonForm" (ngSubmit)="submitVoid()" novalidate class="dialog-form">
        <div class="dialog-form__fields">
          <p class="page-lede">
            The payment of {{ money(voiding()?.amount) }} stays on the bill, marked void, and the
            balance due goes back up.
          </p>
          <lpg-form-field
            label="Reason"
            for="void-reason"
            [control]="reasonForm.controls.reason"
            [messages]="{ required: 'Say why the payment is void.' }"
          >
            <textarea
              pTextarea
              id="void-reason"
              rows="2"
              formControlName="reason"
              [fluid]="true"
            ></textarea>
          </lpg-form-field>
        </div>
        <div class="modal-actions">
          <button pButton type="button" severity="secondary" (click)="close()">Keep payment</button>
          <button pButton type="submit" severity="danger" [disabled]="busy()">Void payment</button>
        </div>
      </form>
    </p-dialog>

    <p-dialog
      [visible]="dialog() === 'cancel'"
      (visibleChange)="!$event && close()"
      header="Cancel this bill?"
      [modal]="true"
      [style]="{ width: '28rem', maxWidth: '95vw' }"
    >
      <form [formGroup]="cancelForm" (ngSubmit)="submitCancel()" novalidate class="dialog-form">
        <div class="dialog-form__fields">
          <p class="page-lede">
            A cancelled bill is kept for the record but no longer counts toward what you owe or the
            input GST. This cannot be undone.
          </p>
          <lpg-form-field label="Reason" for="cancel-reason">
            <textarea
              pTextarea
              id="cancel-reason"
              rows="2"
              formControlName="reason"
              [fluid]="true"
            ></textarea>
          </lpg-form-field>
        </div>
        <div class="modal-actions">
          <button pButton type="button" severity="secondary" (click)="close()">Keep bill</button>
          <button pButton type="submit" severity="danger" [disabled]="busy()">Cancel bill</button>
        </div>
      </form>
    </p-dialog>

    <p-dialog
      [visible]="dialog() === 'terms'"
      (visibleChange)="!$event && close()"
      header="Change terms"
      [modal]="true"
      [style]="{ width: '28rem', maxWidth: '95vw' }"
    >
      <form [formGroup]="termsForm" (ngSubmit)="submitTerms()" novalidate class="dialog-form">
        <div class="dialog-form__fields">
          <lpg-form-field label="Due date" for="terms-due">
            <p-datepicker
              inputId="terms-due"
              formControlName="dueDate"
              [dateFormat]="dateFormat"
              [placeholder]="datePlaceholder"
              [showIcon]="true"
              iconDisplay="input"
              appendTo="body"
              [fluid]="true"
            />
          </lpg-form-field>
          <lpg-form-field label="Terms" for="terms-terms">
            <input pInputText id="terms-terms" type="text" formControlName="terms" [fluid]="true" />
          </lpg-form-field>
          <lpg-form-field label="Notes" for="terms-notes">
            <textarea
              pTextarea
              id="terms-notes"
              rows="2"
              formControlName="notes"
              [fluid]="true"
            ></textarea>
          </lpg-form-field>
        </div>
        <div class="modal-actions">
          <button pButton type="button" severity="secondary" (click)="close()">Cancel</button>
          <button pButton type="submit" [disabled]="busy()">Save</button>
        </div>
      </form>
    </p-dialog>

    <p-dialog
      [visible]="dialog() === 'receive'"
      (visibleChange)="!$event && close()"
      header="Receive stock against this bill"
      [modal]="true"
      [style]="{ width: '34rem', maxWidth: '95vw' }"
    >
      <form [formGroup]="receiveForm" (ngSubmit)="submitReceive()" novalidate class="dialog-form">
        <div class="dialog-form__fields">
          <lpg-form-field
            label="Godown"
            for="recv-warehouse"
            [control]="receiveForm.controls.warehouseId"
            [messages]="{ required: 'Choose the godown the cylinders arrived at.' }"
          >
            <p-select
              [filter]="true"
              [resetFilterOnHide]="true"
              inputId="recv-warehouse"
              formControlName="warehouseId"
              [options]="warehouses()"
              optionLabel="name"
              optionValue="id"
              appendTo="body"
              [fluid]="true"
            />
          </lpg-form-field>
          @for (line of receivable(); track line.id; let i = $index) {
            <lpg-form-field
              [label]="line.description + ' received (of ' + line.due_quantity + ' due)'"
              [for]="'recv-qty-' + i"
              [control]="receiveForm.controls.quantities.controls[i]"
              [messages]="{ max: 'No more than the ' + line.due_quantity + ' still due.' }"
            >
              <p-inputnumber
                [inputId]="'recv-qty-' + i"
                [formControl]="receiveForm.controls.quantities.controls[i]"
                [min]="0"
                [max]="line.due_quantity"
                [fluid]="true"
              />
            </lpg-form-field>
          }
          <lpg-form-field label="Challan number" for="recv-challan">
            <input
              pInputText
              id="recv-challan"
              type="text"
              formControlName="challan"
              [fluid]="true"
            />
          </lpg-form-field>
          <lpg-form-field label="Truck number" for="recv-truck">
            <input pInputText id="recv-truck" type="text" formControlName="truck" [fluid]="true" />
          </lpg-form-field>
        </div>
        <div class="modal-actions">
          <button pButton type="button" severity="secondary" (click)="close()">Cancel</button>
          <button pButton type="submit" [disabled]="busy()">Receive stock</button>
        </div>
      </form>
    </p-dialog>
  `,
})
export class BillDrawer {
  private readonly formBuilder = inject(NonNullableFormBuilder);
  private readonly billService = inject(VendorBillService);
  private readonly inventoryService = inject(InventoryService);
  private readonly notify = inject(NotifyService);
  private readonly permissions = inject(PERMISSION_CHECKER);

  readonly visible = model(false);
  readonly bill = input<VendorBillResponse | null>(null);
  readonly warehouses = input<WarehouseResponse[]>([]);
  /** The bill after any change: the page replaces its copy and refreshes the list. */
  readonly changed = output<VendorBillResponse>();
  readonly edit = output<VendorBillResponse>();

  protected readonly dateFormat = DATE_INPUT_FORMAT;
  protected readonly datePlaceholder = DATE_INPUT_PLACEHOLDER;
  protected readonly modes = PAYMENT_MODES;
  protected readonly today = new Date();
  protected readonly dialog = signal<Dialogs>(null);
  protected readonly busy = signal(false);
  protected readonly voiding = signal<BillPaymentResponse | null>(null);
  protected readonly unlinked = signal<GoodsReceiptResponse[]>([]);

  private has(code: string): boolean {
    return this.permissions()?.permissions?.has(code) ?? false;
  }
  protected readonly canManage = computed(() => this.has('purchases:manage'));
  private readonly live = computed(() => {
    const b = this.bill();
    return !!b && !b.is_cancelled;
  });
  /** Contents lock once stock or a live payment is on the bill; terms never do. */
  private readonly untouched = computed(() => {
    const b = this.bill();
    return (
      !!b &&
      !b.is_cancelled &&
      b.lines.every((line) => line.received_quantity === 0) &&
      b.payments.every((payment) => payment.is_voided)
    );
  });
  protected readonly canEdit = computed(() => this.canManage() && this.untouched());
  protected readonly canCancel = computed(() => this.canManage() && this.untouched());
  protected readonly canPay = computed(
    () => this.has('purchases:pay') && this.live() && Number(this.bill()?.balance_due) > 0,
  );
  protected readonly receivable = computed(() =>
    (this.bill()?.lines ?? []).filter((line) => line.due_quantity > 0),
  );
  protected readonly canReceive = computed(
    () => this.has('inventory:load') && this.live() && this.receivable().length > 0,
  );

  protected readonly paymentForm = this.formBuilder.group({
    amount: ['', [Validators.required, Validators.pattern(/^\d+(\.\d{1,2})?$/)]],
    paidOn: [new Date() as Date | null, [Validators.required]],
    mode: ['bank_transfer' as BillPaymentResponse['mode']],
    reference: [''],
    notes: [''],
  });
  protected readonly reasonForm = this.formBuilder.group({
    reason: ['', [Validators.required, notBlank]],
  });
  protected readonly cancelForm = this.formBuilder.group({ reason: [''] });
  protected readonly termsForm = this.formBuilder.group({
    dueDate: [null as Date | null],
    terms: [''],
    notes: [''],
  });
  protected readonly receiveForm = this.formBuilder.group({
    warehouseId: ['', [Validators.required]],
    quantities: this.formBuilder.array([this.formBuilder.control(0)]),
    challan: [''],
    truck: [''],
  });

  protected readonly lineColumns: DataGridColumn<BillLineResponse>[] = [
    { field: 'description', header: 'Cylinder', flex: 2, minWidth: 150 },
    { field: 'quantity', header: 'Qty', numeric: true, width: 80 },
    {
      field: 'rate',
      header: 'Rate',
      numeric: true,
      minWidth: 110,
      valueFormatter: (v) => this.money(v as string),
    },
    {
      field: 'amount',
      header: 'Amount',
      numeric: true,
      minWidth: 130,
      valueFormatter: (v) => this.money(v as string),
    },
    {
      field: 'gst_rate_percent',
      header: 'GST',
      numeric: true,
      width: 80,
      valueFormatter: (v) => `${Number(v)}%`,
    },
    { field: 'received_quantity', header: 'Received', numeric: true, width: 100 },
    { field: 'due_quantity', header: 'Still due', numeric: true, width: 100 },
  ];

  protected readonly unlinkedColumns: DataGridColumn<GoodsReceiptResponse>[] = [
    {
      field: 'received_at',
      header: 'Received',
      valueFormatter: (v) => formatReportDate(v),
    },
    { field: 'grn_number', header: 'Receipt', valueFormatter: (v) => String(v ?? '—') },
    { field: 'quantity_received', header: 'Qty', numeric: true, width: 80 },
    { field: 'challan_number', header: 'Challan', valueFormatter: (v) => String(v ?? '—') },
    rowActionsColumn<GoodsReceiptResponse>([
      {
        icon: () => 'pi pi-link',
        text: () => 'Link to this bill',
        label: (row) => `Link receipt ${row.grn_number ?? ''} to this bill`,
        onAction: (row) => this.link(row),
      },
    ]),
  ];

  protected readonly paymentColumns = computed<DataGridColumn<BillPaymentResponse>[]>(() => {
    const columns: DataGridColumn<BillPaymentResponse>[] = [
      { field: 'paid_on', header: 'Paid on', valueFormatter: (v) => formatReportDate(v) },
      {
        field: 'amount',
        header: 'Amount',
        numeric: true,
        valueFormatter: (v) => this.money(v as string),
      },
      {
        field: 'mode',
        header: 'Paid by',
        valueFormatter: (v) => MODE_LABELS[String(v)] ?? String(v),
      },
      { field: 'reference', header: 'Reference', valueFormatter: (v) => String(v ?? '—') },
      {
        field: 'is_voided',
        header: 'Status',
        cellRenderer: StatusChipCell,
        cellRendererParams: {
          labelMap: { true: 'Void', false: 'Counted' },
          severityMap: { true: 'secondary', false: 'success' },
        },
        valueFormatter: (v) => (v ? 'Void' : 'Counted'),
      },
    ];
    if (this.has('tenant:configure')) {
      columns.push(
        rowActionsColumn<BillPaymentResponse>([
          {
            icon: () => 'pi pi-ban',
            text: () => 'Void payment',
            severity: () => 'danger',
            label: (row) => `Void the payment of ${this.money(row.amount)}`,
            visible: (row) => !row.is_voided,
            onAction: (row) => {
              this.voiding.set(row);
              this.reasonForm.reset();
              this.dialog.set('void');
            },
          },
        ]),
      );
    }
    return columns;
  });

  constructor() {
    // Receipts that arrived before this bill, offered while there is still stock to put on it.
    effect(() => {
      const b = this.bill();
      this.unlinked.set([]);
      if (!this.visible() || !b || b.is_cancelled || !this.canManage()) return;
      const types = [
        ...new Set(b.lines.filter((l) => l.due_quantity > 0).map((l) => l.cylinder_type_id)),
      ];
      if (types.length === 0) return;
      forkJoin(types.map((id) => this.billService.unlinkedReceipts(b.vendor_id, id))).subscribe({
        next: (groups) => this.unlinked.set(groups.flat()),
      });
    });
  }

  protected money(value: unknown): string {
    return formatCurrencyInr(value);
  }
  protected date(value: string): string {
    return formatReportDate(value);
  }
  protected paymentLabel(b: VendorBillResponse): string {
    return b.is_cancelled ? 'Cancelled' : PAYMENT_STATUS_LABELS[b.payment_status];
  }
  protected receiptLabel(b: VendorBillResponse): string {
    return RECEIPT_STATUS_LABELS[b.receipt_status];
  }

  protected open(which: Dialogs): void {
    if (which === 'cancel') this.cancelForm.reset();
    this.dialog.set(which);
  }
  protected close(): void {
    this.dialog.set(null);
  }

  protected openPayment(): void {
    this.paymentForm.reset({
      amount: this.bill()?.balance_due ?? '',
      paidOn: new Date(),
      mode: 'bank_transfer',
      reference: '',
      notes: '',
    });
    this.dialog.set('payment');
  }

  protected openTerms(): void {
    const b = this.bill();
    if (!b) return;
    this.termsForm.reset({
      dueDate: fromIso(b.due_date),
      terms: b.terms ?? '',
      notes: b.notes ?? '',
    });
    this.dialog.set('terms');
  }

  protected openReceive(): void {
    const quantities = this.receiveForm.controls.quantities;
    quantities.clear();
    for (const line of this.receivable()) {
      quantities.push(
        this.formBuilder.control(line.due_quantity, [
          Validators.min(0),
          Validators.max(line.due_quantity),
        ]),
      );
    }
    this.receiveForm.patchValue({ challan: '', truck: '' });
    if (this.warehouses().length === 1) {
      this.receiveForm.patchValue({ warehouseId: this.warehouses()[0].id });
    }
    this.dialog.set('receive');
  }

  protected submitPayment(): void {
    const b = this.bill();
    if (!b || this.busy()) return;
    if (this.paymentForm.invalid) {
      this.paymentForm.markAllAsTouched();
      return;
    }
    const v = this.paymentForm.getRawValue();
    this.run(
      this.billService.recordPayment(b.id, {
        amount: v.amount,
        paid_on: toIsoDate(v.paidOn) as string,
        mode: v.mode,
        reference: v.reference.trim() || null,
        notes: v.notes.trim() || null,
      }),
      'Payment recorded.',
    );
  }

  protected submitVoid(): void {
    const b = this.bill();
    const payment = this.voiding();
    if (!b || !payment || this.busy()) return;
    if (this.reasonForm.invalid) {
      this.reasonForm.markAllAsTouched();
      return;
    }
    this.run(
      this.billService.voidPayment(b.id, payment.id, this.reasonForm.getRawValue().reason.trim()),
      'Payment voided.',
    );
  }

  protected submitCancel(): void {
    const b = this.bill();
    if (!b || this.busy()) return;
    this.run(
      this.billService.cancelBill(b.id, this.cancelForm.getRawValue().reason.trim()),
      `Bill ${b.bill_number} cancelled.`,
    );
  }

  protected submitTerms(): void {
    const b = this.bill();
    if (!b || this.busy()) return;
    const v = this.termsForm.getRawValue();
    this.run(
      this.billService.updateTerms(b.id, {
        due_date: toIsoDate(v.dueDate),
        terms: v.terms.trim() || null,
        notes: v.notes.trim() || null,
      }),
      'Terms updated.',
    );
  }

  /** One goods receipt per line with something received; the bill is read again after. */
  protected submitReceive(): void {
    const b = this.bill();
    if (!b || this.busy()) return;
    if (this.receiveForm.invalid) {
      this.receiveForm.markAllAsTouched();
      return;
    }
    const v = this.receiveForm.getRawValue();
    const requests = this.receivable()
      .map((line, i) => ({ line, quantity: v.quantities[i] ?? 0 }))
      .filter((entry) => entry.quantity > 0)
      .map(({ line, quantity }) =>
        this.inventoryService.recordGoodsReceipt(v.warehouseId, {
          cylinder_type_id: line.cylinder_type_id,
          quantity_received: quantity,
          vendor_bill_line_id: line.id,
          challan_number: v.challan.trim() || null,
          truck_number: v.truck.trim() || null,
        }),
      );
    if (requests.length === 0) {
      this.notify.warn('Enter how many cylinders arrived on at least one line.');
      return;
    }
    this.busy.set(true);
    forkJoin(requests).subscribe({
      next: () => {
        this.dialog.set(null);
        this.busy.set(false);
        this.notify.success('Stock received against the bill.');
        this.billService.getBill(b.id).subscribe((fresh) => this.changed.emit(fresh));
      },
      error: () => {
        // Some lines may have been booked before one failed: show what the bill says now.
        this.busy.set(false);
        this.billService.getBill(b.id).subscribe((fresh) => this.changed.emit(fresh));
      },
    });
  }

  private link(receipt: GoodsReceiptResponse): void {
    const b = this.bill();
    if (!b) return;
    const line = b.lines.find(
      (l) =>
        l.cylinder_type_id === receipt.cylinder_type_id &&
        l.due_quantity >= receipt.quantity_received,
    );
    if (!line) {
      this.notify.warn('No line on this bill has room for that many cylinders.');
      return;
    }
    this.billService.linkReceipt(receipt.id, line.id).subscribe({
      next: () => {
        this.notify.success('Receipt linked to the bill.');
        this.billService.getBill(b.id).subscribe((fresh) => this.changed.emit(fresh));
      },
    });
  }

  private run(request: Observable<VendorBillResponse>, message: string): void {
    this.busy.set(true);
    request.subscribe({
      next: (bill) => {
        this.busy.set(false);
        this.dialog.set(null);
        this.notify.success(message);
        this.changed.emit(bill);
      },
      error: () => this.busy.set(false),
    });
  }
}
