import { CurrencyPipe } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { debounceTime, filter } from 'rxjs';
import { Drawer } from 'primeng/drawer';
import { Message } from 'primeng/message';
import { Tag } from 'primeng/tag';
import {
  OnlinePaymentService,
  WebSocketService,
  billingChanges$,
  type OnlinePaymentEventResponse,
  type OnlinePaymentResponse,
} from '@lpg/shared/data-access';
import {
  DetailItemComponent,
  DetailListComponent,
  DrawerA11yDirective,
  SectionCardComponent,
  toSentenceCase,
  type ChipSeverity,
} from '@lpg/shared/ui';
import { LpgDateTimePipe, PERMISSION_CHECKER } from '@lpg/shared/util';

const STATUS_LABEL: Record<string, string> = {
  created: 'Waiting for payment',
  paid: 'Paid',
  expired: 'Expired',
  cancelled: 'Cancelled',
};

const STATUS_SEVERITY: Record<string, ChipSeverity> = {
  created: 'info',
  paid: 'success',
  expired: 'secondary',
  cancelled: 'secondary',
};

const EVENT_LABEL: Record<string, string> = {
  'payment_link.paid': 'Payment link paid',
  'payment_link.expired': 'Payment link expired',
  'payment_link.cancelled': 'Payment link cancelled',
  'payment.failed': 'Payment failed',
};

const OUTCOME_LABEL: Record<string, string> = {
  applied: 'Applied',
  ignored: 'Ignored',
  duplicate: 'Repeat',
  unknown_link: 'Unknown link',
};

const OUTCOME_SEVERITY: Record<string, ChipSeverity> = {
  applied: 'success',
  ignored: 'secondary',
  duplicate: 'secondary',
  unknown_link: 'warn',
};

/**
 * What came of the online payments (Razorpay links) made for one order
 * (feature 88): when each was started, what it was for, how it was paid, why a
 * try failed. Shown on the order and in the invoice drawer.
 *
 * Draws nothing for an order that was never offered online payment, so a
 * cash-only order does not get an empty card. The agency admin and the
 * accountant (`payments:audit`) can open the gateway's own log for a payment:
 * every notice Razorpay sent, with what we did with it. Nobody sees a customer's
 * phone, email or UPI address; the log keeps none.
 */
@Component({
  selector: 'lpg-online-payments-section',
  standalone: true,
  imports: [
    CurrencyPipe,
    Drawer,
    DrawerA11yDirective,
    Message,
    Tag,
    SectionCardComponent,
    DetailListComponent,
    DetailItemComponent,
    LpgDateTimePipe,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (payments().length > 0) {
      <lpg-section-card heading="Online payments">
        <div class="online-payments__list">
          @for (payment of payments(); track payment.online_payment_id) {
            <div class="online-payments__row">
              <div class="online-payments__info">
                <span class="online-payments__title">
                  {{ payment.amount | currency: 'INR' }}
                  <p-tag
                    [value]="statusLabel(payment.status)"
                    [severity]="statusSeverity(payment.status)"
                  />
                </span>
                <span class="online-payments__meta">
                  Started {{ payment.created_at | lpgDateTime }}
                  @if (payment.paid_at) {
                    · Paid {{ payment.paid_at | lpgDateTime }}
                  }
                </span>
                @if (payment.method_detail || payment.payment_method) {
                  <span class="online-payments__meta">
                    {{ payment.method_detail || methodLabel(payment.payment_method) }}
                  </span>
                }
                @if (payment.provider_payment_id; as paymentId) {
                  <span class="online-payments__meta">
                    Payment ID
                    @if (canAudit()) {
                      <button
                        type="button"
                        class="online-payments__link"
                        (click)="openLog(payment)"
                      >
                        {{ paymentId }}
                      </button>
                    } @else {
                      {{ paymentId }}
                    }
                  </span>
                } @else if (canAudit()) {
                  <span class="online-payments__meta">
                    <button type="button" class="online-payments__link" (click)="openLog(payment)">
                      Gateway log
                    </button>
                  </span>
                }
                @if (failedCount(payment) > 0) {
                  <span class="online-payments__meta online-payments__meta--failed">
                    {{ failedText(payment) }}
                  </span>
                }
              </div>
            </div>
          }
        </div>
      </lpg-section-card>
    }

    <p-drawer
      [visible]="logPayment() !== null"
      (visibleChange)="closeLog($event)"
      position="right"
      [modal]="true"
      header="Gateway log"
      [style]="{ width: '100%', maxWidth: 'var(--drawer-width-wide)' }"
    >
      <ng-template #content>
        <div class="detail-view">
          <div class="detail-view__fields">
            @if (logPayment(); as payment) {
              <lpg-section-card heading="Payment">
                <lpg-detail-list>
                  <lpg-detail-item label="Amount">{{
                    payment.amount | currency: 'INR'
                  }}</lpg-detail-item>
                  <lpg-detail-item label="Status">{{
                    statusLabel(payment.status)
                  }}</lpg-detail-item>
                  @if (payment.provider_payment_id) {
                    <lpg-detail-item label="Payment ID">{{
                      payment.provider_payment_id
                    }}</lpg-detail-item>
                  }
                  <lpg-detail-item label="Failed tries">{{ failedCount(payment) }}</lpg-detail-item>
                </lpg-detail-list>
              </lpg-section-card>

              <lpg-section-card heading="Notices from Razorpay">
                @if (logLoading()) {
                  <p class="online-payments__hint">Loading…</p>
                } @else if (logFailed()) {
                  <p-message severity="error">Could not load the gateway log. Try again.</p-message>
                } @else if (log().length === 0) {
                  <p class="online-payments__hint">
                    Razorpay has not sent anything about this payment yet.
                  </p>
                } @else {
                  <div class="online-payments__list">
                    @for (entry of log(); track entry.event_id) {
                      <div class="online-payments__row online-payments__row--log">
                        <div class="online-payments__info">
                          <span class="online-payments__title">
                            {{ eventLabel(entry.event_type) }}
                            <p-tag
                              [value]="outcomeLabel(entry.outcome)"
                              [severity]="outcomeSeverity(entry.outcome)"
                            />
                          </span>
                          <span class="online-payments__meta">{{
                            entry.received_at | lpgDateTime
                          }}</span>
                          <span class="online-payments__meta">Event {{ entry.event_id }}</span>
                          <details class="online-payments__payload">
                            <summary>What Razorpay sent</summary>
                            <pre>{{ payloadText(entry) }}</pre>
                          </details>
                        </div>
                      </div>
                    }
                  </div>
                }
              </lpg-section-card>
            }
          </div>
        </div>
      </ng-template>
    </p-drawer>
  `,
  styles: [
    `
      :host {
        display: contents;
      }

      .online-payments__list {
        display: flex;
        flex-direction: column;
      }

      /* Rows inside a card, divided by lines, not boxes of their own. */
      .online-payments__row {
        padding-block: var(--spacing-sm);
        border-block-end: var(--border-width) solid var(--color-border-default);
        font-size: var(--typography-body-small-font-size);
      }

      .online-payments__row:last-child {
        border-block-end: 0;
      }

      .online-payments__info {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-xs);
        min-inline-size: 0;
      }

      .online-payments__title {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: var(--spacing-sm);
        font-weight: var(--typography-label-font-weight);
      }

      .online-payments__meta {
        color: var(--color-text-secondary);
        font-size: var(--typography-caption-font-size);
        overflow-wrap: anywhere;
      }

      .online-payments__meta--failed {
        color: var(--color-status-danger);
      }

      .online-payments__hint {
        margin: 0;
        padding-block: var(--spacing-sm);
        color: var(--color-text-secondary);
        font-size: var(--typography-body-small-font-size);
      }

      .online-payments__link {
        padding: 0;
        border: 0;
        background: none;
        font: inherit;
        color: var(--color-action-primary);
        text-decoration: underline;
        text-underline-offset: 2px;
        cursor: pointer;
      }

      .online-payments__link:hover {
        color: var(--color-action-primary-hover);
      }

      .online-payments__link:focus-visible {
        outline: var(--component-focus-ring-width) solid var(--color-action-primary);
        outline-offset: 2px;
        border-radius: 2px;
      }

      .online-payments__payload summary {
        cursor: pointer;
        color: var(--color-action-primary);
        font-size: var(--typography-caption-font-size);
      }

      .online-payments__payload pre {
        margin: var(--spacing-xs) 0 0;
        padding: var(--spacing-sm);
        overflow-x: auto;
        border-radius: var(--radius-sm);
        border: var(--border-width) solid var(--color-border-default);
        background: var(--color-surface-base);
        font-size: var(--typography-caption-font-size);
        white-space: pre-wrap;
        overflow-wrap: anywhere;
      }
    `,
  ],
})
export class OnlinePaymentsSection {
  private readonly service = inject(OnlinePaymentService);
  private readonly permissions = inject(PERMISSION_CHECKER);

  /** The order whose online payments are shown. */
  readonly orderId = input.required<string>();

  protected readonly payments = signal<OnlinePaymentResponse[]>([]);
  protected readonly canAudit = computed(
    () => this.permissions()?.permissions?.has('payments:audit') ?? false,
  );

  protected readonly logPayment = signal<OnlinePaymentResponse | null>(null);
  protected readonly log = signal<OnlinePaymentEventResponse[]>([]);
  protected readonly logLoading = signal(false);
  protected readonly logFailed = signal(false);

  constructor() {
    effect(() => {
      const orderId = this.orderId();
      this.payments.set([]);
      untracked(() => this.load(orderId));
    });
    // A payment arrived, failed or closed while the screen is open.
    billingChanges$(inject(WebSocketService))
      .pipe(
        filter((change) => !change || change.order_id === this.orderId()),
        debounceTime(300),
        takeUntilDestroyed(),
      )
      .subscribe(() => this.load(this.orderId()));
  }

  private load(orderId: string): void {
    this.service.listForOrder(orderId).subscribe({
      next: (items) => {
        // A slower answer for an order we have since moved away from is dropped.
        if (orderId === this.orderId()) this.payments.set(items);
      },
      // The section is extra detail: if it cannot load, show nothing rather than an error.
      error: () => undefined,
    });
  }

  protected statusLabel(status: string): string {
    return STATUS_LABEL[status] ?? toSentenceCase(status);
  }

  protected statusSeverity(status: string): ChipSeverity {
    return STATUS_SEVERITY[status] ?? 'secondary';
  }

  protected eventLabel(type: string): string {
    return EVENT_LABEL[type] ?? type;
  }

  protected outcomeLabel(outcome: string): string {
    return OUTCOME_LABEL[outcome] ?? toSentenceCase(outcome);
  }

  protected outcomeSeverity(outcome: string): ChipSeverity {
    return OUTCOME_SEVERITY[outcome] ?? 'secondary';
  }

  protected methodLabel(method: string | null | undefined): string {
    return method ? toSentenceCase(method) : '';
  }

  protected failedCount(payment: OnlinePaymentResponse): number {
    return payment.failed_attempts ?? 0;
  }

  protected failedText(payment: OnlinePaymentResponse): string {
    const count = this.failedCount(payment);
    const tries = count === 1 ? '1 failed try' : `${count} failed tries`;
    return payment.failure_reason ? `${tries} · last: ${payment.failure_reason}` : tries;
  }

  protected payloadText(entry: OnlinePaymentEventResponse): string {
    return JSON.stringify(entry.payload, null, 2);
  }

  protected openLog(payment: OnlinePaymentResponse): void {
    this.logPayment.set(payment);
    this.log.set([]);
    this.logFailed.set(false);
    this.logLoading.set(true);
    this.service.events(payment.online_payment_id).subscribe({
      next: (items) => {
        if (this.logPayment()?.online_payment_id !== payment.online_payment_id) return;
        this.log.set(items);
        this.logLoading.set(false);
      },
      error: () => {
        if (this.logPayment()?.online_payment_id !== payment.online_payment_id) return;
        this.logFailed.set(true);
        this.logLoading.set(false);
      },
    });
  }

  protected closeLog(visible: boolean): void {
    if (!visible) this.logPayment.set(null);
  }
}
