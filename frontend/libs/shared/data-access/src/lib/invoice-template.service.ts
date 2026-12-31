import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiConfiguration } from './generated/api-configuration';
import { getInvoiceTemplateApiV1InvoiceTemplateGet } from './generated/fn/invoice-template/get-invoice-template-api-v-1-invoice-template-get';
import { removeInvoiceImageApiV1InvoiceTemplateImageDelete } from './generated/fn/invoice-template/remove-invoice-image-api-v-1-invoice-template-image-delete';
import { saveInvoiceTemplateApiV1InvoiceTemplatePut } from './generated/fn/invoice-template/save-invoice-template-api-v-1-invoice-template-put';
import type { InvoiceTemplateChoices } from './generated/models/invoice-template-choices';
import type { InvoiceTemplateResponse } from './generated/models/invoice-template-response';
import type { PreviewInvoiceTemplateRequest } from './generated/models/preview-invoice-template-request';

export type InvoiceImage = 'logo' | 'signature';

/** How the agency's invoices look: layout, colour, logo and signature (ADR-086). */
@Injectable({ providedIn: 'root' })
export class InvoiceTemplateService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ApiConfiguration);

  get(): Observable<InvoiceTemplateResponse> {
    return getInvoiceTemplateApiV1InvoiceTemplateGet(this.http, this.config.rootUrl).pipe(
      map((res) => res.body),
    );
  }

  save(body: InvoiceTemplateChoices): Observable<InvoiceTemplateResponse> {
    return saveInvoiceTemplateApiV1InvoiceTemplatePut(this.http, this.config.rootUrl, {
      body,
    }).pipe(map((res) => res.body));
  }

  upload(image: InvoiceImage, file: File): Observable<InvoiceTemplateResponse> {
    const form = new FormData();
    form.append('file', file);
    return this.http.post<InvoiceTemplateResponse>(
      `${this.config.rootUrl}/api/v1/invoice-template/${image}`,
      form,
    );
  }

  remove(image: InvoiceImage): Observable<InvoiceTemplateResponse> {
    return removeInvoiceImageApiV1InvoiceTemplateImageDelete(this.http, this.config.rootUrl, {
      image,
    }).pipe(map((res) => res.body));
  }

  /** A sample invoice with these choices, as a PDF. Saves nothing. */
  preview(body: PreviewInvoiceTemplateRequest): Observable<Blob> {
    return this.http.post(`${this.config.rootUrl}/api/v1/invoice-template/preview`, body, {
      responseType: 'blob',
    });
  }
}
