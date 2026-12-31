import {
  ChangeDetectionStrategy,
  Component,
  OnDestroy,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { Meta } from '@angular/platform-browser';
import { ActivatedRoute } from '@angular/router';
import { ButtonDirective } from 'primeng/button';
import {
  PaymentResultService,
  type PaymentResultResponse,
  type PaymentReturnParams,
} from '@lpg/shared/data-access';
import { DetailItemComponent, DetailListComponent, formatCurrencyInr } from '@lpg/shared/ui';
import { formatDisplayDateTime } from '@lpg/shared/util';
import { CustomerAppLinkService } from '../open-app/customer-app-link.service';

/** While our record has not caught up with the gateway, ask again this often... */
export const CONFIRM_POLL_MS = 3000;
/** ...and this many times before saying it is still being confirmed. */
export const CONFIRM_MAX_CHECKS = 10;

/**
 * The page Razorpay returns the customer's browser to after the hosted
 * payment page (feature 88). Public: the customer has no sign-in here, so it
 * lives outside the shell and its guards, like `/login`.
 *
 * It never decides anything. It asks the server, which checks Razorpay's
 * signature on this address and, while our own record is still open, asks
 * Razorpay itself, then shows what the server says. A made-up address gets
 * the same neutral "could not confirm" as one that expired, so the page tells
 * a stranger nothing about any payment.
 */
@Component({
  selector: 'lpg-payment-result',
  standalone: true,
  imports: [ButtonDirective, DetailListComponent, DetailItemComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="payment-result">
      <div class="payment-result__content" aria-live="polite">
        @switch (view()) {
          @case ('checking') {
            <i class="pi pi-spin pi-spinner payment-result__icon" aria-hidden="true"></i>
            <h1 class="payment-result__title">Checking your payment…</h1>
            <p class="payment-result__desc">This takes a few seconds.</p>
          }
          @case ('paid') {
            <i
              class="pi pi-check-circle payment-result__icon payment-result__icon--success"
              aria-hidden="true"
            ></i>
            <h1 class="payment-result__title">Payment received</h1>
            <p class="payment-result__desc">
              Thank you.
              @if (result()?.order_number; as orderNumber) {
                Your payment for order
                <span class="payment-result__nowrap">{{ orderNumber }}</span> has been received.
              } @else {
                Your payment has been received.
              }
              You can close this page.
            </p>
            <lpg-detail-list class="payment-result__details">
              @if (result()?.order_number; as orderNumber) {
                <lpg-detail-item label="Order">{{ orderNumber }}</lpg-detail-item>
              }
              <lpg-detail-item label="Amount paid">{{ amountText() }}</lpg-detail-item>
              @if (paidOnText(); as paidOn) {
                <lpg-detail-item label="Paid on">{{ paidOn }}</lpg-detail-item>
              }
              @if (result()?.method; as method) {
                <lpg-detail-item label="Paid with">{{ method }}</lpg-detail-item>
              }
              @if (result()?.payment_id; as paymentId) {
                <lpg-detail-item label="Payment ID">{{ paymentId }}</lpg-detail-item>
              }
            </lpg-detail-list>
            @if (openAppUrl(); as appUrl) {
              <div class="payment-result__actions">
                <a pButton [href]="appUrl">Open the app</a>
              </div>
            }
          }
          @case ('confirming') {
            <i class="pi pi-spin pi-spinner payment-result__icon" aria-hidden="true"></i>
            <h1 class="payment-result__title">We are confirming your payment</h1>
            <p class="payment-result__desc">
              The bank has accepted it and we are waiting for the final confirmation. Please do not
              pay again.
            </p>
          }
          @case ('slow') {
            <i
              class="pi pi-clock payment-result__icon payment-result__icon--warning"
              aria-hidden="true"
            ></i>
            <h1 class="payment-result__title">Still confirming</h1>
            <p class="payment-result__desc">
              This is taking longer than usual. If money was taken from your account, your agency
              will see the payment soon, so you do not need to pay again. You can check again below.
            </p>
            <div class="payment-result__actions">
              <button pButton type="button" severity="secondary" (click)="checkAgain()">
                Check again
              </button>
              @if (openAppUrl(); as appUrl) {
                <a pButton severity="secondary" [href]="appUrl">Open the app</a>
              }
            </div>
          }
          @case ('not_completed') {
            <i
              class="pi pi-times-circle payment-result__icon payment-result__icon--danger"
              aria-hidden="true"
            ></i>
            <h1 class="payment-result__title">Payment not completed</h1>
            <p class="payment-result__desc">
              @if (result()?.failure_reason; as reason) {
                {{ reason }}.
              }
              If any money was taken from your account, the bank returns it automatically, usually
              within 5 to 7 working days.
            </p>
            @if (result()?.retry_url || openAppUrl()) {
              <div class="payment-result__actions">
                @if (result()?.retry_url; as retryUrl) {
                  <a
                    pButton
                    [href]="retryUrl"
                    rel="noopener noreferrer"
                    referrerpolicy="no-referrer"
                  >
                    Try again
                  </a>
                }
                @if (openAppUrl(); as appUrl) {
                  <a
                    pButton
                    [severity]="result()?.retry_url ? 'secondary' : undefined"
                    [href]="appUrl"
                  >
                    Open the app
                  </a>
                }
              </div>
            }
          }
          @case ('unreachable') {
            <i
              class="pi pi-wifi payment-result__icon payment-result__icon--warning"
              aria-hidden="true"
            ></i>
            <h1 class="payment-result__title">We could not check your payment</h1>
            <p class="payment-result__desc">
              Please check your internet connection and try again. Your payment is not affected.
            </p>
            <div class="payment-result__actions">
              <button pButton type="button" severity="secondary" (click)="checkAgain()">
                Check again
              </button>
            </div>
          }
          @default {
            <i class="pi pi-question-circle payment-result__icon" aria-hidden="true"></i>
            <h1 class="payment-result__title">We could not confirm this payment</h1>
            <p class="payment-result__desc">
              This link is not valid, or it has expired. If you have paid, your agency will see the
              payment shortly. If you are unsure, please contact your agency.
            </p>
          }
        }
      </div>
    </main>
  `,
  styles: [
    `
      :host {
        display: block;
        min-block-size: 100vh;
      }

      .payment-result {
        display: flex;
        align-items: center;
        justify-content: center;
        min-block-size: 100vh;
        padding: var(--spacing-lg);
      }

      .payment-result__content {
        display: flex;
        flex-direction: column;
        align-items: center;
        text-align: center;
        gap: var(--spacing-sm);
        inline-size: 100%;
        max-inline-size: 30rem;
      }

      .payment-result__icon {
        font-size: 2.5rem;
        color: var(--color-text-secondary);
        margin-block-end: var(--spacing-sm);
      }

      .payment-result__icon--success {
        color: var(--color-status-success);
      }

      .payment-result__icon--warning {
        color: var(--color-status-warning);
      }

      .payment-result__icon--danger {
        color: var(--color-status-danger);
      }

      .payment-result__title {
        font-size: var(--typography-heading1-font-size);
        font-weight: var(--typography-heading1-font-weight);
        letter-spacing: -0.025em;
        margin: 0;
      }

      .payment-result__desc {
        color: var(--color-text-secondary);
        font-size: var(--typography-body-font-size);
        margin: 0;
      }

      .payment-result__nowrap {
        white-space: nowrap;
      }

      .payment-result__details {
        inline-size: 100%;
        margin-block-start: var(--spacing-md);
        text-align: start;
      }

      .payment-result__actions {
        display: flex;
        flex-wrap: wrap;
        justify-content: center;
        gap: var(--spacing-sm);
        margin-block-start: var(--spacing-lg);
      }
    `,
  ],
})
export class PaymentResultPage implements OnInit, OnDestroy {
  private readonly route = inject(ActivatedRoute);
  private readonly service = inject(PaymentResultService);
  private readonly meta = inject(Meta);
  private readonly appLink = inject(CustomerAppLinkService);

  private params: PaymentReturnParams = {};
  private checks = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private readonly noIndex = { name: 'robots', content: 'noindex' };

  /** What the server last said; null until the first answer. */
  protected readonly result = signal<PaymentResultResponse | null>(null);
  protected readonly unreachable = signal(false);
  /** True once we have asked as often as we will without the customer asking again. */
  protected readonly gaveUp = signal(false);

  protected readonly view = computed<
    'checking' | 'paid' | 'confirming' | 'slow' | 'not_completed' | 'unreachable' | 'unverified'
  >(() => {
    if (this.unreachable()) return 'unreachable';
    const result = this.result();
    if (result === null) return 'checking';
    if (result.state === 'confirming') return this.gaveUp() ? 'slow' : 'confirming';
    return result.state === 'paid' || result.state === 'not_completed'
      ? result.state
      : 'unverified';
  });

  /**
   * "Open the app" on this order: Android only, and only once the server has
   * verified the return address (that is when it names the order).
   */
  protected readonly openAppUrl = computed(() =>
    this.appLink.intentUrlFor(this.result()?.order_id, { fallbackToPage: true }),
  );

  protected readonly amountText = computed(() => {
    const result = this.result();
    if (!result?.amount) return '';
    return !result.currency || result.currency === 'INR'
      ? formatCurrencyInr(result.amount)
      : `${result.amount} ${result.currency}`;
  });

  protected readonly paidOnText = computed(() => {
    const paidAt = this.result()?.paid_at;
    return paidAt ? formatDisplayDateTime(paidAt) : '';
  });

  ngOnInit(): void {
    // The address carries a signature and a payment id: keep it out of search engines.
    this.meta.addTag(this.noIndex);

    const query = this.route.snapshot.queryParamMap;
    this.params = {
      razorpay_payment_id: query.get('razorpay_payment_id'),
      razorpay_payment_link_id: query.get('razorpay_payment_link_id'),
      razorpay_payment_link_reference_id: query.get('razorpay_payment_link_reference_id'),
      razorpay_payment_link_status: query.get('razorpay_payment_link_status'),
      razorpay_signature: query.get('razorpay_signature'),
    };
    // Opened by hand, with nothing from Razorpay: there is nothing to ask about.
    if (!Object.values(this.params).some(Boolean)) {
      this.result.set({ state: 'unverified' });
      return;
    }
    this.check();
  }

  ngOnDestroy(): void {
    this.stopWaiting();
    this.meta.removeTag(`name="${this.noIndex.name}"`);
  }

  protected checkAgain(): void {
    this.checks = 0;
    this.gaveUp.set(false);
    this.unreachable.set(false);
    this.check();
  }

  private check(): void {
    this.stopWaiting();
    this.checks += 1;
    this.service.get(this.params).subscribe({
      next: (result) => {
        this.unreachable.set(false);
        this.result.set(result);
        if (result.state !== 'confirming') return;
        if (this.checks >= CONFIRM_MAX_CHECKS) {
          this.gaveUp.set(true);
          return;
        }
        this.timer = setTimeout(() => this.check(), CONFIRM_POLL_MS);
      },
      error: () => this.unreachable.set(true),
    });
  }

  private stopWaiting(): void {
    if (this.timer !== null) {
      clearTimeout(this.timer);
      this.timer = null;
    }
  }
}
