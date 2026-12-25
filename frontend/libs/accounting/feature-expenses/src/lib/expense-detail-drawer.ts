import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  input,
  model,
  output,
  signal,
} from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ButtonDirective } from 'primeng/button';
import { Dialog } from 'primeng/dialog';
import { Drawer } from 'primeng/drawer';
import { Textarea } from 'primeng/textarea';
import { ExpenseService, NotifyService, type ExpenseResponse } from '@lpg/shared/data-access';
import {
  DetailItemComponent,
  DetailListComponent,
  DrawerA11yDirective,
  FormFieldComponent,
  SectionCardComponent,
  formatCurrencyInr,
  formatReportDate,
} from '@lpg/shared/ui';
import { PERMISSION_CHECKER, notBlank } from '@lpg/shared/util';
import { MODE_LABELS } from './expense-labels';

/**
 * One expense (feature 87), read-only, with Change and Void in its footer for
 * the people allowed to. An expense is never deleted: a wrong one is voided with
 * a reason, stays on the list struck through and counts in no total.
 */
@Component({
  selector: 'lpg-expense-detail-drawer',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    ButtonDirective,
    Dialog,
    Drawer,
    DrawerA11yDirective,
    Textarea,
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
      header="Expense"
      styleClass="w-full"
      [style]="{ width: '100%', maxWidth: 'var(--drawer-width)' }"
    >
      <ng-template #content>
        @if (expense(); as e) {
          <div class="detail-view">
            <div class="detail-view__fields">
              <lpg-section-card heading="Expense">
                <lpg-detail-list>
                  <lpg-detail-item label="Date">{{ date(e.expense_date) }}</lpg-detail-item>
                  <lpg-detail-item label="Category">{{ e.category_name }}</lpg-detail-item>
                  <lpg-detail-item label="Amount">{{ money(e.amount) }}</lpg-detail-item>
                  <lpg-detail-item label="Paid by">{{ mode(e.mode) }}</lpg-detail-item>
                  <lpg-detail-item label="Paid to">{{ e.paid_to || '—' }}</lpg-detail-item>
                  <lpg-detail-item label="Reference">{{ e.reference || '—' }}</lpg-detail-item>
                  <lpg-detail-item label="Vehicle">{{
                    e.vehicle_registration || '—'
                  }}</lpg-detail-item>
                  <lpg-detail-item label="Trip">{{
                    e.route_date ? 'Trip of ' + date(e.route_date) : '—'
                  }}</lpg-detail-item>
                  <lpg-detail-item label="Bill">
                    @if (e.bill_url) {
                      <a class="link" [href]="e.bill_url" target="_blank" rel="noopener noreferrer"
                        >View bill</a
                      >
                    } @else {
                      —
                    }
                  </lpg-detail-item>
                  <lpg-detail-item label="Notes">{{ e.notes || '—' }}</lpg-detail-item>
                </lpg-detail-list>
              </lpg-section-card>

              @if (e.is_voided) {
                <lpg-section-card heading="Voided">
                  <lpg-detail-list>
                    <lpg-detail-item label="Voided on">{{ date(e.voided_at) }}</lpg-detail-item>
                    <lpg-detail-item label="Reason">{{ e.void_reason || '—' }}</lpg-detail-item>
                  </lpg-detail-list>
                  <p class="page-lede">
                    This expense stays on the list but counts in no total, and cannot be changed.
                  </p>
                </lpg-section-card>
              }
            </div>
            <div class="modal-actions">
              <button pButton type="button" severity="secondary" (click)="visible.set(false)">
                Close
              </button>
              @if (canVoid()) {
                <button
                  pButton
                  type="button"
                  severity="danger"
                  [outlined]="true"
                  (click)="openVoid()"
                >
                  Void
                </button>
              }
              @if (canChange()) {
                <button pButton type="button" (click)="edit.emit(e)">Change</button>
              }
            </div>
          </div>
        }
      </ng-template>
    </p-drawer>

    <p-dialog
      [visible]="voiding()"
      (visibleChange)="!$event && voiding.set(false)"
      header="Void this expense?"
      [modal]="true"
      [style]="{ width: '28rem', maxWidth: '95vw' }"
    >
      <form [formGroup]="reasonForm" (ngSubmit)="submitVoid()" novalidate class="dialog-form">
        <div class="dialog-form__fields">
          <p class="page-lede">
            The expense of {{ money(expense()?.amount) }} stays on the list, marked voided, and
            counts in no total. This cannot be undone.
          </p>
          <lpg-form-field
            label="Reason"
            for="expense-void-reason"
            [control]="reasonForm.controls.reason"
            [messages]="{ required: 'Say why the expense is void.' }"
          >
            <textarea
              pTextarea
              id="expense-void-reason"
              rows="2"
              formControlName="reason"
              [fluid]="true"
            ></textarea>
          </lpg-form-field>
        </div>
        <div class="modal-actions">
          <button pButton type="button" severity="secondary" (click)="voiding.set(false)">
            Keep expense
          </button>
          <button pButton type="submit" severity="danger" [disabled]="busy()">Void expense</button>
        </div>
      </form>
    </p-dialog>
  `,
})
export class ExpenseDetailDrawer {
  private readonly formBuilder = inject(NonNullableFormBuilder);
  private readonly expenseService = inject(ExpenseService);
  private readonly notify = inject(NotifyService);
  private readonly permissions = inject(PERMISSION_CHECKER);

  readonly visible = model(false);
  readonly expense = input<ExpenseResponse | null>(null);
  /** Change was chosen: the page closes this drawer and opens the form. */
  readonly edit = output<ExpenseResponse>();
  /** The expense after it was voided: the page refreshes its list and summary. */
  readonly voided = output<ExpenseResponse>();

  /** The void dialog; the page opens it straight from a row's Void action. */
  readonly voiding = model(false);
  protected readonly busy = signal(false);
  protected readonly reasonForm = this.formBuilder.group({
    reason: ['', [Validators.required, notBlank]],
  });

  private has(code: string): boolean {
    return this.permissions()?.permissions?.has(code) ?? false;
  }
  protected readonly canChange = computed(
    () => this.has('expenses:manage') && !this.expense()?.is_voided,
  );
  protected readonly canVoid = computed(
    () => this.has('tenant:configure') && !this.expense()?.is_voided,
  );

  protected money(value: unknown): string {
    return formatCurrencyInr(value);
  }
  protected date(value: string | null | undefined): string {
    return value ? formatReportDate(value) : '—';
  }
  protected mode(value: string): string {
    return MODE_LABELS[value] ?? value;
  }

  protected openVoid(): void {
    this.reasonForm.reset();
    this.voiding.set(true);
  }

  protected submitVoid(): void {
    const e = this.expense();
    if (!e || this.busy()) return;
    if (this.reasonForm.invalid) {
      this.reasonForm.markAllAsTouched();
      return;
    }
    this.busy.set(true);
    this.expenseService.voidExpense(e.id, this.reasonForm.getRawValue().reason.trim()).subscribe({
      next: (voided) => {
        this.busy.set(false);
        this.voiding.set(false);
        this.notify.success('Expense voided.');
        this.voided.emit(voided);
      },
      error: () => this.busy.set(false),
    });
  }
}
