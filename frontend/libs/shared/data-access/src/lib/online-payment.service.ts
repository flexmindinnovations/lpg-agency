import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiConfiguration } from './generated/api-configuration';
import { listOnlinePaymentEventsApiV1OnlinePaymentsOnlinePaymentIdEventsGet } from './generated/fn/online-payments/list-online-payment-events-api-v-1-online-payments-online-payment-id-events-get';
import { listOrderOnlinePaymentsApiV1OrdersOrderIdOnlinePaymentsGet } from './generated/fn/online-payments/list-order-online-payments-api-v-1-orders-order-id-online-payments-get';
import type { OnlinePaymentEventResponse } from './generated/models/online-payment-event-response';
import type { OnlinePaymentResponse } from './generated/models/online-payment-response';

/** What staff see of the online payments (Razorpay links) made for an order (feature 88). */
@Injectable({ providedIn: 'root' })
export class OnlinePaymentService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ApiConfiguration);

  /** Every try to pay this order online, newest first. */
  listForOrder(orderId: string): Observable<OnlinePaymentResponse[]> {
    return listOrderOnlinePaymentsApiV1OrdersOrderIdOnlinePaymentsGet(
      this.http,
      this.config.rootUrl,
      { order_id: orderId },
    ).pipe(map((res) => res.body.items));
  }

  /**
   * What the gateway sent about one payment, oldest first. Needs `payments:audit`
   * (agency admin, accountant); anyone else gets a 403.
   */
  events(onlinePaymentId: string): Observable<OnlinePaymentEventResponse[]> {
    return listOnlinePaymentEventsApiV1OnlinePaymentsOnlinePaymentIdEventsGet(
      this.http,
      this.config.rootUrl,
      { online_payment_id: onlinePaymentId },
    ).pipe(map((res) => res.body.items));
  }
}
