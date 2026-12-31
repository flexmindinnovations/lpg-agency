import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiConfiguration } from './generated/api-configuration';
import { getWhatsappConversationApiV1WhatsappConversationsConversationIdGet } from './generated/fn/whats-app-inbox/get-whatsapp-conversation-api-v-1-whatsapp-conversations-conversation-id-get';
import { listWhatsappConversationsApiV1WhatsappConversationsGet } from './generated/fn/whats-app-inbox/list-whatsapp-conversations-api-v-1-whatsapp-conversations-get';
import { sendWhatsappReplyApiV1WhatsappConversationsConversationIdMessagesPost } from './generated/fn/whats-app-inbox/send-whatsapp-reply-api-v-1-whatsapp-conversations-conversation-id-messages-post';
import { setWhatsappAssistantApiV1WhatsappConversationsConversationIdAssistantPut } from './generated/fn/whats-app-inbox/set-whatsapp-assistant-api-v-1-whatsapp-conversations-conversation-id-assistant-put';
import { getWhatsappUnreadApiV1WhatsappUnreadGet } from './generated/fn/whats-app-inbox/get-whatsapp-unread-api-v-1-whatsapp-unread-get';
import { markWhatsappReadApiV1WhatsappConversationsConversationIdReadPost } from './generated/fn/whats-app-inbox/mark-whatsapp-read-api-v-1-whatsapp-conversations-conversation-id-read-post';
import type { WhatsAppUnreadResponse } from './generated/models/whats-app-unread-response';
import type { WhatsAppConversationResponse } from './generated/models/whats-app-conversation-response';
import type { WhatsAppConversationSummaryResponse } from './generated/models/whats-app-conversation-summary-response';
import type { WhatsAppMessageResponse } from './generated/models/whats-app-message-response';

/** The agency's WhatsApp chats: read them, reply, and take over from the
 * assistant or hand back (ADR-087). */
@Injectable({ providedIn: 'root' })
export class WhatsAppInboxService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ApiConfiguration);

  list(): Observable<WhatsAppConversationSummaryResponse[]> {
    return listWhatsappConversationsApiV1WhatsappConversationsGet(
      this.http,
      this.config.rootUrl,
    ).pipe(map((res) => res.body));
  }

  get(conversationId: string): Observable<WhatsAppConversationResponse> {
    return getWhatsappConversationApiV1WhatsappConversationsConversationIdGet(
      this.http,
      this.config.rootUrl,
      { conversation_id: conversationId },
    ).pipe(map((res) => res.body));
  }

  unread(): Observable<WhatsAppUnreadResponse> {
    return getWhatsappUnreadApiV1WhatsappUnreadGet(this.http, this.config.rootUrl).pipe(
      map((res) => res.body),
    );
  }

  /** `upTo` is the time of the newest message shown, so a later one stays unread. */
  markRead(conversationId: string, upTo: string): Observable<void> {
    return markWhatsappReadApiV1WhatsappConversationsConversationIdReadPost(
      this.http,
      this.config.rootUrl,
      { conversation_id: conversationId, body: { up_to: upTo } },
    ).pipe(map(() => undefined));
  }

  reply(conversationId: string, body: string): Observable<WhatsAppMessageResponse> {
    return sendWhatsappReplyApiV1WhatsappConversationsConversationIdMessagesPost(
      this.http,
      this.config.rootUrl,
      { conversation_id: conversationId, body: { body } },
    ).pipe(map((res) => res.body));
  }

  setAssistantPaused(conversationId: string, paused: boolean): Observable<void> {
    return setWhatsappAssistantApiV1WhatsappConversationsConversationIdAssistantPut(
      this.http,
      this.config.rootUrl,
      { conversation_id: conversationId, body: { paused } },
    ).pipe(map(() => undefined));
  }
}
