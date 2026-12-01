import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiConfiguration } from './generated/api-configuration';
import { getWhatsappSettingsApiV1WhatsappSettingsGet } from './generated/fn/whats-app-settings/get-whatsapp-settings-api-v-1-whatsapp-settings-get';
import { setWhatsappSettingsApiV1WhatsappSettingsPut } from './generated/fn/whats-app-settings/set-whatsapp-settings-api-v-1-whatsapp-settings-put';
import { removeWhatsappSettingsApiV1WhatsappSettingsDelete } from './generated/fn/whats-app-settings/remove-whatsapp-settings-api-v-1-whatsapp-settings-delete';
import { rotateWhatsappWebhookApiV1WhatsappSettingsRotateWebhookPost } from './generated/fn/whats-app-settings/rotate-whatsapp-webhook-api-v-1-whatsapp-settings-rotate-webhook-post';
import { testWhatsappSettingsApiV1WhatsappSettingsTestPost } from './generated/fn/whats-app-settings/test-whatsapp-settings-api-v-1-whatsapp-settings-test-post';
import type { SetWhatsAppSettingsRequest } from './generated/models/set-whats-app-settings-request';
import type { WhatsAppSettingsResponse } from './generated/models/whats-app-settings-response';
import type { WhatsAppTestResponse } from './generated/models/whats-app-test-response';

/** The agency's own WhatsApp Cloud API setup (ADR-080). The access token and
 * app secret are write-only: the server never sends them back, only flags. */
@Injectable({ providedIn: 'root' })
export class WhatsAppSettingsService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ApiConfiguration);

  get(): Observable<WhatsAppSettingsResponse> {
    return getWhatsappSettingsApiV1WhatsappSettingsGet(this.http, this.config.rootUrl).pipe(
      map((res) => res.body),
    );
  }

  save(body: SetWhatsAppSettingsRequest): Observable<WhatsAppSettingsResponse> {
    return setWhatsappSettingsApiV1WhatsappSettingsPut(this.http, this.config.rootUrl, {
      body,
    }).pipe(map((res) => res.body));
  }

  remove(): Observable<void> {
    return removeWhatsappSettingsApiV1WhatsappSettingsDelete(this.http, this.config.rootUrl).pipe(
      map(() => undefined),
    );
  }

  /** Issues a new callback URL and verify token; the old ones stop working at once. */
  rotateWebhook(): Observable<WhatsAppSettingsResponse> {
    return rotateWhatsappWebhookApiV1WhatsappSettingsRotateWebhookPost(
      this.http,
      this.config.rootUrl,
    ).pipe(map((res) => res.body));
  }

  /** One authenticated call to Meta with the saved token and number. */
  test(): Observable<WhatsAppTestResponse> {
    return testWhatsappSettingsApiV1WhatsappSettingsTestPost(this.http, this.config.rootUrl).pipe(
      map((res) => res.body),
    );
  }
}
