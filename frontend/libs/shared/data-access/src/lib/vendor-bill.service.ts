import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiConfiguration } from './generated/api-configuration';
import { cancelBillApiV1VendorBillsBillIdCancelPost } from './generated/fn/vendor-bills/cancel-bill-api-v-1-vendor-bills-bill-id-cancel-post';
import { getBillApiV1VendorBillsBillIdGet } from './generated/fn/vendor-bills/get-bill-api-v-1-vendor-bills-bill-id-get';
import { inputGstApiV1VendorBillsInputGstGet } from './generated/fn/vendor-bills/input-gst-api-v-1-vendor-bills-input-gst-get';
import { linkReceiptApiV1GoodsReceiptNotesReceiptIdLinkBillLinePost } from './generated/fn/vendor-bills/link-receipt-api-v-1-goods-receipt-notes-receipt-id-link-bill-line-post';
import { listBillsApiV1VendorBillsGet } from './generated/fn/vendor-bills/list-bills-api-v-1-vendor-bills-get';
import { recordBillApiV1VendorBillsPost } from './generated/fn/vendor-bills/record-bill-api-v-1-vendor-bills-post';
import { recordPaymentApiV1VendorBillsBillIdPaymentsPost } from './generated/fn/vendor-bills/record-payment-api-v-1-vendor-bills-bill-id-payments-post';
import { unlinkedReceiptsApiV1VendorBillsUnlinkedReceiptsGet } from './generated/fn/vendor-bills/unlinked-receipts-api-v-1-vendor-bills-unlinked-receipts-get';
import { updateBillApiV1VendorBillsBillIdPut } from './generated/fn/vendor-bills/update-bill-api-v-1-vendor-bills-bill-id-put';
import { updateTermsApiV1VendorBillsBillIdTermsPatch } from './generated/fn/vendor-bills/update-terms-api-v-1-vendor-bills-bill-id-terms-patch';
import { voidPaymentApiV1VendorBillsBillIdPaymentsPaymentIdVoidPost } from './generated/fn/vendor-bills/void-payment-api-v-1-vendor-bills-bill-id-payments-payment-id-void-post';
import type { BillPaymentRequest } from './generated/models/bill-payment-request';
import type { GoodsReceiptResponse } from './generated/models/goods-receipt-response';
import type { InputGstSummaryResponse } from './generated/models/input-gst-summary-response';
import type { VendorBillPageResponse } from './generated/models/vendor-bill-page-response';
import type { VendorBillRequest } from './generated/models/vendor-bill-request';
import type { VendorBillResponse } from './generated/models/vendor-bill-response';
import type { VendorBillTermsRequest } from './generated/models/vendor-bill-terms-request';

/** What the bills list can be narrowed by; each is optional. */
export interface VendorBillFilters {
  skip?: number;
  limit?: number;
  search?: string | null;
  vendorId?: string | null;
  paymentStatus?: 'unpaid' | 'part_paid' | 'paid' | null;
  receiptStatus?: 'none' | 'partial' | 'complete' | null;
  dateFrom?: string | null;
  dateTo?: string | null;
  includeCancelled?: boolean;
}

/**
 * Vendor bills (feature 85): the bill an agency receives for cylinders, what has
 * been paid against it and what has been received on it. Thin wrapper over the
 * generated `/vendor-bills` client; every change returns the whole bill.
 */
@Injectable({ providedIn: 'root' })
export class VendorBillService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ApiConfiguration);

  listBills(filters: VendorBillFilters = {}): Observable<VendorBillPageResponse> {
    return listBillsApiV1VendorBillsGet(this.http, this.config.rootUrl, {
      skip: filters.skip,
      limit: filters.limit,
      search: filters.search || undefined,
      vendor_id: filters.vendorId || undefined,
      payment_status: filters.paymentStatus || undefined,
      receipt_status: filters.receiptStatus || undefined,
      date_from: filters.dateFrom || undefined,
      date_to: filters.dateTo || undefined,
      include_cancelled: filters.includeCancelled || undefined,
    }).pipe(map((response) => response.body));
  }

  getBill(billId: string): Observable<VendorBillResponse> {
    return getBillApiV1VendorBillsBillIdGet(this.http, this.config.rootUrl, {
      bill_id: billId,
    }).pipe(map((response) => response.body));
  }

  recordBill(body: VendorBillRequest): Observable<VendorBillResponse> {
    return recordBillApiV1VendorBillsPost(this.http, this.config.rootUrl, { body }).pipe(
      map((response) => response.body),
    );
  }

  /** Replaces the bill's contents; the server refuses once stock or a payment is on it. */
  updateBill(billId: string, body: VendorBillRequest): Observable<VendorBillResponse> {
    return updateBillApiV1VendorBillsBillIdPut(this.http, this.config.rootUrl, {
      bill_id: billId,
      body,
    }).pipe(map((response) => response.body));
  }

  /** Due date, terms and notes stay editable whatever has happened to the bill. */
  updateTerms(billId: string, body: VendorBillTermsRequest): Observable<VendorBillResponse> {
    return updateTermsApiV1VendorBillsBillIdTermsPatch(this.http, this.config.rootUrl, {
      bill_id: billId,
      body,
    }).pipe(map((response) => response.body));
  }

  cancelBill(billId: string, reason?: string): Observable<VendorBillResponse> {
    return cancelBillApiV1VendorBillsBillIdCancelPost(this.http, this.config.rootUrl, {
      bill_id: billId,
      body: { reason: reason || null },
    }).pipe(map((response) => response.body));
  }

  recordPayment(billId: string, body: BillPaymentRequest): Observable<VendorBillResponse> {
    return recordPaymentApiV1VendorBillsBillIdPaymentsPost(this.http, this.config.rootUrl, {
      bill_id: billId,
      body,
    }).pipe(map((response) => response.body));
  }

  voidPayment(billId: string, paymentId: string, reason: string): Observable<VendorBillResponse> {
    return voidPaymentApiV1VendorBillsBillIdPaymentsPaymentIdVoidPost(
      this.http,
      this.config.rootUrl,
      { bill_id: billId, payment_id: paymentId, body: { reason } },
    ).pipe(map((response) => response.body));
  }

  /** Receipts from this vendor, for this cylinder type, that no bill has claimed yet. */
  unlinkedReceipts(vendorId: string, cylinderTypeId: string): Observable<GoodsReceiptResponse[]> {
    return unlinkedReceiptsApiV1VendorBillsUnlinkedReceiptsGet(this.http, this.config.rootUrl, {
      vendor_id: vendorId,
      cylinder_type_id: cylinderTypeId,
    }).pipe(map((response) => response.body));
  }

  linkReceipt(receiptId: string, billLineId: string): Observable<GoodsReceiptResponse> {
    return linkReceiptApiV1GoodsReceiptNotesReceiptIdLinkBillLinePost(
      this.http,
      this.config.rootUrl,
      { receipt_id: receiptId, body: { vendor_bill_line_id: billLineId } },
    ).pipe(map((response) => response.body));
  }

  /** The GST paid on bills dated in the range, month by month (cancelled bills left out). */
  inputGst(dateFrom: string, dateTo: string): Observable<InputGstSummaryResponse> {
    return inputGstApiV1VendorBillsInputGstGet(this.http, this.config.rootUrl, {
      date_from: dateFrom,
      date_to: dateTo,
    }).pipe(map((response) => response.body));
  }
}
