import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiConfiguration } from './generated/api-configuration';
import {
  paymentResultApiV1PaymentsResultGet,
  type PaymentResultApiV1PaymentsResultGet$Params,
} from './generated/fn/online-payments/payment-result-api-v-1-payments-result-get';
import type { PaymentResultResponse } from './generated/models/payment-result-response';

/** The five values Razorpay puts on the address it returns the customer to. */
export type PaymentReturnParams = PaymentResultApiV1PaymentsResultGet$Params;

/**
 * What the public page shown after paying may say (feature 88).
 *
 * The call needs no sign-in: the customer's browser makes it. The server shows
 * details only when Razorpay's signature on the return address checks out, and
 * answers every other address with the same empty `unverified` state.
 */
@Injectable({ providedIn: 'root' })
export class PaymentResultService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ApiConfiguration);

  get(params: PaymentReturnParams): Observable<PaymentResultResponse> {
    return paymentResultApiV1PaymentsResultGet(this.http, this.config.rootUrl, params).pipe(
      map((res) => res.body),
    );
  }
}
