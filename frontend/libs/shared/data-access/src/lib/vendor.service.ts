import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiConfiguration } from './generated/api-configuration';
import { createVendorApiV1VendorsPost } from './generated/fn/vendors/create-vendor-api-v-1-vendors-post';
import { getVendorApiV1VendorsVendorIdGet } from './generated/fn/vendors/get-vendor-api-v-1-vendors-vendor-id-get';
import { listVendorsApiV1VendorsGet } from './generated/fn/vendors/list-vendors-api-v-1-vendors-get';
import { setVendorActiveApiV1VendorsVendorIdActivePost } from './generated/fn/vendors/set-vendor-active-api-v-1-vendors-vendor-id-active-post';
import { updateVendorApiV1VendorsVendorIdPut } from './generated/fn/vendors/update-vendor-api-v-1-vendors-vendor-id-put';
import type { VendorRequest } from './generated/models/vendor-request';
import type { VendorResponse } from './generated/models/vendor-response';

/** The server never returns more than this many vendors in one page. */
const MAX_PAGE = 200;

/**
 * Cylinder suppliers (feature 84): OMCs, their plants and depots. Thin wrapper
 * over the generated `/vendors` client. An agency has a handful, so the list is
 * read in one page rather than paged.
 */
@Injectable({ providedIn: 'root' })
export class VendorService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ApiConfiguration);

  /** All vendors, A to Z; pass `activeOnly` for the ones a new receipt may use. */
  listVendors(options: { activeOnly?: boolean } = {}): Observable<VendorResponse[]> {
    return listVendorsApiV1VendorsGet(this.http, this.config.rootUrl, {
      limit: MAX_PAGE,
      is_active: options.activeOnly ? true : undefined,
    }).pipe(map((response) => response.body.items));
  }

  /** One vendor, for the edit page to load by the id in its address. */
  getVendor(vendorId: string): Observable<VendorResponse> {
    return getVendorApiV1VendorsVendorIdGet(this.http, this.config.rootUrl, {
      vendor_id: vendorId,
    }).pipe(map((response) => response.body));
  }

  createVendor(body: VendorRequest): Observable<VendorResponse> {
    return createVendorApiV1VendorsPost(this.http, this.config.rootUrl, { body }).pipe(
      map((response) => response.body),
    );
  }

  /** Replaces the vendor's details with the whole record, as the edit form sends it. */
  updateVendor(vendorId: string, body: VendorRequest): Observable<VendorResponse> {
    return updateVendorApiV1VendorsVendorIdPut(this.http, this.config.rootUrl, {
      vendor_id: vendorId,
      body,
    }).pipe(map((response) => response.body));
  }

  setActive(vendorId: string, isActive: boolean): Observable<VendorResponse> {
    return setVendorActiveApiV1VendorsVendorIdActivePost(this.http, this.config.rootUrl, {
      vendor_id: vendorId,
      body: { is_active: isActive },
    }).pipe(map((response) => response.body));
  }
}
