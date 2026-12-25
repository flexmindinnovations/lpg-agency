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
  untracked,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { map, type Observable } from 'rxjs';
import {
  AbstractControl,
  NonNullableFormBuilder,
  ReactiveFormsModule,
  ValidationErrors,
  Validators,
} from '@angular/forms';
import { ButtonDirective } from 'primeng/button';
import { DatePicker } from 'primeng/datepicker';
import { Drawer } from 'primeng/drawer';
import { InputText } from 'primeng/inputtext';
import { Select } from 'primeng/select';
import { Textarea } from 'primeng/textarea';
import {
  DeliveryService,
  ExpenseService,
  NotifyService,
  type ExpenseCategoryResponse,
  type ExpenseResponse,
  type RouteResponse,
  type VehicleResponse,
} from '@lpg/shared/data-access';
import { DocumentUploadComponent, DrawerA11yDirective, FormFieldComponent } from '@lpg/shared/ui';
import {
  DATE_INPUT_FORMAT,
  DATE_INPUT_PLACEHOLDER,
  PERMISSION_CHECKER,
  toIsoDate,
} from '@lpg/shared/util';
import {
  AMOUNT_PATTERN,
  BACKDATE_LIMIT_DAYS,
  PAYMENT_MODES,
  fromIso,
  type PaymentMode,
} from './expense-labels';

/** Money must be more than nothing; the pattern alone lets "0" and "0.00" through. */
function aboveZero(control: AbstractControl<string>): ValidationErrors | null {
  const value = Number(control.value);
  return control.value && Number.isFinite(value) && value <= 0 ? { min: true } : null;
}

function sentenceCase(text: string): string {
  const spaced = text.replace(/_/g, ' ');
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

/**
 * Records a new expense or changes one (feature 87). Nine fields, so a side
 * drawer. Vehicle and trip are optional links and are offered only to people who
 * may see vehicles and trips; the trips offered are those on the expense's date,
 * and picking one fills in its vehicle, because the server refuses a trip run by
 * another vehicle.
 */
@Component({
  selector: 'lpg-expense-form-drawer',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    ButtonDirective,
    DatePicker,
    Drawer,
    DrawerA11yDirective,
    InputText,
    Select,
    DocumentUploadComponent,
    Textarea,
    FormFieldComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <p-drawer
      [visible]="visible()"
      (visibleChange)="visible.set($event)"
      position="right"
      [modal]="true"
      [closeOnEscape]="true"
      [header]="expense() ? 'Change expense' : 'Add an expense'"
      styleClass="w-full"
      [style]="{ width: '100%', maxWidth: 'var(--drawer-width)' }"
    >
      <ng-template #content>
        <form [formGroup]="form" (ngSubmit)="submit()" novalidate class="dialog-form">
          <div class="dialog-form__fields">
            <lpg-form-field
              label="Date"
              for="expense-date"
              [control]="form.controls.expenseDate"
              [hint]="dateHint()"
              [messages]="{ required: 'Choose the date of the expense.' }"
            >
              <p-datepicker
                inputId="expense-date"
                formControlName="expenseDate"
                [dateFormat]="dateFormat"
                [placeholder]="datePlaceholder"
                [minDate]="earliest()"
                [maxDate]="today"
                [showIcon]="true"
                iconDisplay="input"
                appendTo="body"
                [fluid]="true"
              />
            </lpg-form-field>

            <lpg-form-field
              label="Category"
              for="expense-category"
              [control]="form.controls.categoryId"
              [messages]="{ required: 'Choose a category.' }"
            >
              <p-select
                [filter]="true"
                [resetFilterOnHide]="true"
                inputId="expense-category"
                formControlName="categoryId"
                [options]="categoryOptions()"
                optionLabel="name"
                optionValue="id"
                placeholder="Choose a category"
                appendTo="body"
                [fluid]="true"
              />
            </lpg-form-field>

            <lpg-form-field
              label="Amount (₹)"
              for="expense-amount"
              [control]="form.controls.amount"
              [messages]="{
                required: 'Enter the amount.',
                pattern: 'Enter an amount like 1500 or 1500.50.',
                min: 'The amount must be more than 0.',
              }"
            >
              <input
                pInputText
                id="expense-amount"
                type="text"
                inputmode="decimal"
                formControlName="amount"
                [fluid]="true"
              />
            </lpg-form-field>

            <lpg-form-field label="Paid by" for="expense-mode" [control]="form.controls.mode">
              <p-select
                [filter]="true"
                [resetFilterOnHide]="true"
                inputId="expense-mode"
                formControlName="mode"
                [options]="modes"
                optionLabel="label"
                optionValue="value"
                appendTo="body"
                [fluid]="true"
              />
            </lpg-form-field>

            <lpg-form-field label="Paid to" for="expense-paid-to" hint="Who was paid, if it helps.">
              <input
                pInputText
                id="expense-paid-to"
                type="text"
                maxlength="300"
                formControlName="paidTo"
                [fluid]="true"
              />
            </lpg-form-field>

            <lpg-form-field
              label="Reference"
              for="expense-reference"
              hint="Bill number, UTR or cheque number."
            >
              <input
                pInputText
                id="expense-reference"
                type="text"
                maxlength="200"
                formControlName="reference"
                [fluid]="true"
              />
            </lpg-form-field>

            @if (canPickVehicle()) {
              <lpg-form-field
                label="Vehicle"
                for="expense-vehicle"
                hint="For fuel, repairs and the like, so the cost per vehicle adds up."
              >
                <p-select
                  [filter]="true"
                  [resetFilterOnHide]="true"
                  [showClear]="true"
                  inputId="expense-vehicle"
                  formControlName="vehicleId"
                  [options]="vehicles()"
                  optionLabel="registration_number"
                  optionValue="id"
                  placeholder="No vehicle"
                  appendTo="body"
                  [fluid]="true"
                />
              </lpg-form-field>
            }

            @if (canPickTrip()) {
              <lpg-form-field
                label="Trip"
                for="expense-trip"
                hint="Tolls and fuel on a trip. Shows the trips on the date above."
              >
                <p-select
                  [filter]="true"
                  [resetFilterOnHide]="true"
                  [showClear]="true"
                  inputId="expense-trip"
                  formControlName="routeId"
                  [options]="tripOptions()"
                  optionLabel="label"
                  optionValue="value"
                  placeholder="No trip"
                  [emptyMessage]="tripsLoading() ? 'Loading trips…' : 'No trips on this date.'"
                  appendTo="body"
                  [fluid]="true"
                  (onChange)="onTripPicked($event.value)"
                />
              </lpg-form-field>
            }

            <lpg-form-field
              label="Bill"
              for="expense-bill-upload"
              hint="Optional. A photo or PDF of the bill or receipt."
            >
              @if (currentBillUrl(); as url) {
                <div class="bill-current">
                  <a class="link" [href]="url" target="_blank" rel="noopener noreferrer"
                    >View current bill</a
                  >
                  <button
                    pButton
                    type="button"
                    severity="danger"
                    size="small"
                    [text]="true"
                    (click)="removeBill()"
                  >
                    Remove
                  </button>
                </div>
              } @else {
                <lpg-document-upload
                  accept="image/*,application/pdf"
                  inputId="expense-bill-upload"
                  hint="JPG, PNG or PDF · up to 10 MB"
                  [uploader]="billUploader"
                  (uploaded)="billRef.set($event.blobRef)"
                  (cleared)="billRef.set(null)"
                />
              }
            </lpg-form-field>

            <lpg-form-field label="Notes" for="expense-notes">
              <textarea
                pTextarea
                id="expense-notes"
                rows="3"
                maxlength="1000"
                formControlName="notes"
                [fluid]="true"
              ></textarea>
            </lpg-form-field>
          </div>
          <div class="modal-actions">
            <button pButton type="button" severity="secondary" (click)="visible.set(false)">
              Cancel
            </button>
            <button pButton type="submit" [disabled]="busy()">
              {{ expense() ? 'Save changes' : 'Add expense' }}
            </button>
          </div>
        </form>
      </ng-template>
    </p-drawer>
  `,
  styles: [
    `
      .bill-current {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--spacing-sm);
      }
    `,
  ],
})
export class ExpenseFormDrawer {
  private readonly formBuilder = inject(NonNullableFormBuilder);
  private readonly expenseService = inject(ExpenseService);
  private readonly deliveryService = inject(DeliveryService);
  private readonly notify = inject(NotifyService);
  private readonly permissions = inject(PERMISSION_CHECKER);

  readonly visible = model(false);
  /** The expense being changed, or `null` to record a new one. */
  readonly expense = input<ExpenseResponse | null>(null);
  /** Every category; the ones switched off are offered only on an expense that already has one. */
  readonly categories = input<ExpenseCategoryResponse[]>([]);
  readonly vehicles = input<VehicleResponse[]>([]);
  /** The saved expense: the page refreshes its list and summary. */
  readonly saved = output<ExpenseResponse>();

  protected readonly dateFormat = DATE_INPUT_FORMAT;
  protected readonly datePlaceholder = DATE_INPUT_PLACEHOLDER;
  protected readonly modes = PAYMENT_MODES;
  protected readonly today = new Date();
  protected readonly busy = signal(false);
  protected readonly tripsLoading = signal(false);
  private readonly trips = signal<RouteResponse[]>([]);
  private readonly chosenDate = signal<string | null>(null);

  /** The bill photo to save with the expense: the one it already has, or a new upload. */
  protected readonly billRef = signal<string | null>(null);
  /** A link to the bill the expense already has; gone once it is removed. */
  protected readonly currentBillUrl = signal<string | null>(null);

  protected readonly billUploader = (file: File): Observable<{ blobRef: string }> =>
    this.expenseService.uploadBill(file).pipe(map((r) => ({ blobRef: r.bill_ref })));

  protected removeBill(): void {
    this.billRef.set(null);
    this.currentBillUrl.set(null);
  }

  protected readonly form = this.formBuilder.group({
    expenseDate: [new Date() as Date | null, [Validators.required]],
    categoryId: ['', [Validators.required]],
    amount: ['', [Validators.required, Validators.pattern(AMOUNT_PATTERN), aboveZero]],
    mode: ['cash' as PaymentMode],
    paidTo: [''],
    reference: [''],
    vehicleId: [null as string | null],
    routeId: [null as string | null],
    notes: [''],
  });

  private has(code: string): boolean {
    return this.permissions()?.permissions?.has(code) ?? false;
  }
  /** Only an agency admin may date an expense more than 90 days back. */
  private readonly mayBackdate = computed(() => this.has('tenant:configure'));
  protected readonly canPickVehicle = computed(
    () => this.has('vehicles:read') && this.vehicles().length > 0,
  );
  protected readonly canPickTrip = computed(() => this.has('routes:read'));

  /** The earliest date offered: 90 days back, unless an admin or the expense is already older. */
  protected readonly earliest = computed(() => {
    const own = fromIso(this.expense()?.expense_date);
    if (this.mayBackdate()) return null;
    const limit = new Date();
    limit.setDate(limit.getDate() - BACKDATE_LIMIT_DAYS);
    return own && own < limit ? own : limit;
  });
  protected readonly dateHint = computed(() =>
    this.mayBackdate()
      ? ''
      : `Up to ${BACKDATE_LIMIT_DAYS} days back. For an older one, ask an agency admin.`,
  );

  protected readonly categoryOptions = computed(() => {
    const own = this.expense()?.category_id;
    return this.categories().filter((c) => c.is_active || c.id === own);
  });

  /** The trips on the chosen date, narrowed to the chosen vehicle when there is one. */
  protected readonly tripOptions = computed(() => {
    const registration = new Map(this.vehicles().map((v) => [v.id, v.registration_number]));
    const vehicleId = this.vehicleIdValue();
    const options = this.trips()
      .filter((trip) => !vehicleId || trip.vehicle_id === vehicleId)
      .map((trip) => ({
        value: trip.id,
        label: `${registration.get(trip.vehicle_id) ?? 'Trip'} · ${sentenceCase(trip.status)}`,
      }));
    const linked = this.routeIdValue();
    if (linked && !options.some((o) => o.value === linked)) {
      options.unshift({ value: linked, label: 'The linked trip' });
    }
    return options;
  });

  private readonly vehicleIdValue = signal<string | null>(null);
  private readonly routeIdValue = signal<string | null>(null);

  constructor() {
    this.form.controls.expenseDate.valueChanges
      .pipe(takeUntilDestroyed())
      .subscribe((date) => this.onDateChanged(toIsoDate(date)));
    this.form.controls.vehicleId.valueChanges
      .pipe(takeUntilDestroyed())
      .subscribe((id) => this.onVehicleChanged(id));
    this.form.controls.routeId.valueChanges
      .pipe(takeUntilDestroyed())
      .subscribe((id) => this.routeIdValue.set(id));

    // Each time the drawer opens, start from the expense (or a blank one).
    effect(() => {
      if (this.visible()) untracked(() => this.resetForm());
    });
  }

  private resetForm(): void {
    const expense = this.expense();
    this.form.reset(
      {
        expenseDate: fromIso(expense?.expense_date) ?? new Date(),
        categoryId: expense?.category_id ?? '',
        amount: expense?.amount ?? '',
        mode: expense?.mode ?? 'cash',
        paidTo: expense?.paid_to ?? '',
        reference: expense?.reference ?? '',
        vehicleId: expense?.vehicle_id ?? null,
        routeId: expense?.route_id ?? null,
        notes: expense?.notes ?? '',
      },
      { emitEvent: false },
    );
    this.vehicleIdValue.set(expense?.vehicle_id ?? null);
    this.routeIdValue.set(expense?.route_id ?? null);
    this.billRef.set(expense?.bill_ref ?? null);
    this.currentBillUrl.set(expense?.bill_url ?? null);
    this.onDateChanged(toIsoDate(this.form.controls.expenseDate.value), true);
  }

  private onDateChanged(iso: string | null, force = false): void {
    if (!iso || !this.canPickTrip()) return;
    if (!force && iso === this.chosenDate()) return;
    this.chosenDate.set(iso);
    this.tripsLoading.set(true);
    this.deliveryService.listRoutes(1, 100, undefined, undefined, iso, iso).subscribe({
      next: (page) => {
        this.trips.set(page.items);
        this.tripsLoading.set(false);
      },
      error: () => {
        this.trips.set([]);
        this.tripsLoading.set(false);
      },
    });
  }

  private onVehicleChanged(vehicleId: string | null): void {
    this.vehicleIdValue.set(vehicleId);
    const linked = this.form.controls.routeId.value;
    const trip = this.trips().find((t) => t.id === linked);
    // A trip run by another vehicle cannot stay: the server would refuse it.
    if (vehicleId && trip && trip.vehicle_id !== vehicleId) {
      this.form.controls.routeId.setValue(null);
    }
  }

  protected onTripPicked(routeId: string | null): void {
    const trip = this.trips().find((t) => t.id === routeId);
    if (trip && this.canPickVehicle()) this.form.controls.vehicleId.setValue(trip.vehicle_id);
  }

  protected submit(): void {
    if (this.busy()) return;
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const v = this.form.getRawValue();
    const body = {
      expense_date: toIsoDate(v.expenseDate) as string,
      category_id: v.categoryId,
      amount: v.amount,
      mode: v.mode,
      paid_to: v.paidTo.trim() || null,
      reference: v.reference.trim() || null,
      notes: v.notes.trim() || null,
      vehicle_id: v.vehicleId,
      route_id: v.routeId,
      bill_ref: this.billRef(),
    };
    const existing = this.expense();
    this.busy.set(true);
    (existing
      ? this.expenseService.updateExpense(existing.id, body)
      : this.expenseService.recordExpense(body)
    ).subscribe({
      next: (saved) => {
        this.busy.set(false);
        this.visible.set(false);
        this.notify.success(existing ? 'Expense changed.' : 'Expense added.');
        this.saved.emit(saved);
      },
      error: () => this.busy.set(false),
    });
  }
}
