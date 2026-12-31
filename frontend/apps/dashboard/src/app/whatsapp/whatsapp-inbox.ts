import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  OnInit,
  afterRenderEffect,
  computed,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { DatePipe } from '@angular/common';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { map, merge } from 'rxjs';
import { ButtonDirective } from 'primeng/button';
import { InputText } from 'primeng/inputtext';
import { Message } from 'primeng/message';
import { Tag } from 'primeng/tag';
import { Textarea } from 'primeng/textarea';
import { HeaderTitlePortalDirective } from '@lpg/shared/ui/app-shell';
import { EmptyStateComponent, PageHeaderComponent, SectionCardComponent } from '@lpg/shared/ui';
import {
  AuthTokenStore,
  NotifyService,
  WebSocketService,
  WhatsAppInboxService,
  errorMessageFor,
  type WhatsAppConversationResponse,
  type WhatsAppConversationSummaryResponse,
} from '@lpg/shared/data-access';

/**
 * The agency's WhatsApp chats (ADR-087): what customers wrote, what the AI
 * assistant answered, and replies from staff. A staff reply pauses the
 * assistant for that chat until it is resumed here.
 */
@Component({
  selector: 'lpg-whatsapp-inbox',
  standalone: true,
  imports: [
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    ButtonDirective,
    InputText,
    Message,
    Tag,
    Textarea,
    EmptyStateComponent,
    HeaderTitlePortalDirective,
    PageHeaderComponent,
    SectionCardComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <ng-template lpgHeaderTitlePortal>
      <lpg-page-header
        title="WhatsApp"
        subtitle="Customer chats, with the assistant's answers. Reply to take a chat over."
      />
    </ng-template>

    <div class="inbox">
      <lpg-section-card heading="Chats" class="inbox__list">
        <input
          pInputText
          type="search"
          aria-label="Search chats by name or phone number"
          placeholder="Search name or number"
          [formControl]="search"
          [fluid]="true"
        />
        @if (visibleChats().length) {
          <ul class="chats">
            @for (item of visibleChats(); track item.id) {
              <li>
                <button
                  type="button"
                  class="chat-row"
                  [class.chat-row--active]="item.id === selectedId()"
                  [attr.aria-current]="item.id === selectedId() ? 'true' : null"
                  (click)="open(item.id)"
                >
                  <span class="chat-row__top">
                    <span class="chat-row__name">{{
                      item.customer_name || item.phone_number
                    }}</span>
                    <span class="chat-row__time">{{
                      item.last_message_at | date: 'd MMM, h:mm a'
                    }}</span>
                  </span>
                  <span class="chat-row__last">{{ item.last_message }}</span>
                  <span class="chat-row__tags">
                    @if (item.assistant_paused) {
                      <p-tag severity="warn" value="With staff" />
                    }
                    @if (item.last_sender === 'customer') {
                      <p-tag severity="info" value="Not answered" />
                    }
                  </span>
                </button>
              </li>
            }
          </ul>
        } @else if (loaded()) {
          <lpg-empty-state
            icon="pi pi-comments"
            [title]="chats().length ? 'No chat matches' : 'No messages yet'"
            [description]="
              chats().length
                ? 'Try another name or number.'
                : 'Chats appear here when customers message your WhatsApp number.'
            "
            [compact]="true"
          />
        }
      </lpg-section-card>

      @if (chat(); as current) {
        <lpg-section-card
          class="inbox__thread"
          [heading]="current.customer_name || current.phone_number"
        >
          @if (canReply()) {
            <button
              headerActions
              pButton
              type="button"
              severity="secondary"
              [outlined]="true"
              [disabled]="switching()"
              (click)="togglePaused(current)"
            >
              {{ current.assistant_paused ? 'Resume assistant' : 'Take over' }}
            </button>
          }
          <div class="thread-panel">
            <p class="thread__meta">
              {{ current.phone_number }}
              @if (current.customer_id) {
                · <a [routerLink]="['/customers', current.customer_id]">Open customer record</a>
              } @else {
                · No customer account with this number
              }
            </p>
            @if (current.assistant_paused) {
              <p-message severity="warn">
                The assistant is paused for this chat. It will not answer until you resume it.
              </p-message>
            }

            <ol #thread class="thread" aria-label="Messages" tabindex="0">
              @for (message of current.messages; track message.id) {
                <li class="bubble" [class.bubble--ours]="message.sender !== 'customer'">
                  <span class="bubble__who">
                    @switch (message.sender) {
                      @case ('assistant') {
                        <i class="pi pi-sparkles" aria-hidden="true"></i> AI assistant
                      }
                      @case ('staff') {
                        {{ message.sender_name }}
                      }
                      @default {
                        Customer
                      }
                    }
                  </span>
                  <span class="bubble__body">{{ message.body }}</span>
                  <span class="bubble__time">
                    {{ message.created_at | date: 'd MMM, h:mm a' }}
                    @if (message.status === 'failed') {
                      <p-tag severity="danger" value="Not delivered" />
                    }
                  </span>
                </li>
              }
            </ol>

            @if (canReply()) {
              @if (current.reply_until) {
                <div class="composer">
                  <textarea
                    pTextarea
                    rows="2"
                    maxlength="4096"
                    aria-label="Reply to the customer"
                    placeholder="Type a reply. Enter sends, Shift+Enter adds a line."
                    [formControl]="draft"
                    (keydown.enter)="onEnter($event)"
                  ></textarea>
                  <button pButton type="button" [disabled]="sending()" (click)="send()">
                    @if (sending()) {
                      <i class="pi pi-spin pi-spinner"></i>
                    }
                    Send
                  </button>
                </div>
                <p class="thread__meta">
                  Replies are possible until {{ current.reply_until | date: 'd MMM, h:mm a' }}.
                </p>
              } @else {
                <p-message severity="info">
                  WhatsApp only allows a reply within 24 hours of the customer's last message. Call
                  the customer instead.
                </p-message>
              }
            }
          </div>
        </lpg-section-card>
      } @else {
        <lpg-section-card class="inbox__thread">
          <lpg-empty-state
            icon="pi pi-whatsapp"
            title="Choose a chat"
            description="Its messages appear here."
          />
        </lpg-section-card>
      }
    </div>
  `,
  styles: [
    `
      .inbox {
        display: grid;
        grid-template-columns: minmax(16rem, 22rem) minmax(0, 1fr);
        align-items: start;
        gap: var(--spacing-lg);
        padding-block-end: var(--spacing-xl);
      }
      @media (max-width: 60rem) {
        .inbox {
          grid-template-columns: minmax(0, 1fr);
        }
      }
      .chats,
      .thread {
        list-style: none;
        margin: 0;
        padding: 0;
        overflow-y: auto;
      }
      .chats {
        max-block-size: 65vh;
      }
      .chats li + li {
        border-block-start: var(--border-width) solid var(--color-border-default);
      }
      .chat-row {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-xs);
        inline-size: 100%;
        padding: var(--spacing-sm);
        border: 0;
        background: transparent;
        color: var(--color-text-primary);
        font: inherit;
        text-align: start;
        cursor: pointer;
      }
      .chat-row:hover,
      .chat-row--active {
        background: var(--color-surface-overlay);
      }
      .chat-row__top {
        display: flex;
        justify-content: space-between;
        gap: var(--spacing-sm);
      }
      .chat-row__name {
        font-weight: 600;
      }
      .chat-row__time,
      .bubble__time,
      .bubble__who,
      .thread__meta {
        color: var(--color-text-secondary);
        font-size: var(--typography-caption-font-size);
      }
      .chat-row__last {
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        color: var(--color-text-secondary);
        font-size: var(--typography-body-small-font-size);
      }
      .chat-row__tags {
        display: flex;
        gap: var(--spacing-xs);
      }
      .thread__meta {
        margin: 0;
      }
      .thread-panel {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-md);
      }
      .thread {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-sm);
        max-block-size: 55vh;
      }
      .bubble {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-xs);
        align-self: flex-start;
        max-inline-size: min(36rem, 85%);
        padding: var(--spacing-sm) var(--spacing-md);
        border: var(--border-width) solid var(--color-border-default);
        border-radius: var(--radius-card);
      }
      .bubble--ours {
        align-self: flex-end;
        background: var(--color-surface-overlay);
      }
      .bubble__body {
        white-space: pre-wrap;
        overflow-wrap: anywhere;
      }
      .composer {
        display: flex;
        align-items: flex-end;
        gap: var(--spacing-sm);
      }
      .composer textarea {
        flex: 1;
        resize: vertical;
      }
    `,
  ],
})
export class WhatsAppInbox implements OnInit {
  private readonly service = inject(WhatsAppInboxService);
  private readonly tokenStore = inject(AuthTokenStore);
  private readonly realtime = inject(WebSocketService);
  private readonly notify = inject(NotifyService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly thread = viewChild<ElementRef<HTMLElement>>('thread');

  protected readonly search = new FormControl('', { nonNullable: true });
  protected readonly draft = new FormControl('', { nonNullable: true });
  private readonly searchText = signal('');

  protected readonly chats = signal<WhatsAppConversationSummaryResponse[]>([]);
  protected readonly loaded = signal(false);
  protected readonly selectedId = signal<string | null>(null);
  protected readonly chat = signal<WhatsAppConversationResponse | null>(null);
  protected readonly sending = signal(false);
  protected readonly switching = signal(false);

  protected readonly canReply = computed(
    () => this.tokenStore.principal()?.permissions.has('whatsapp:reply') ?? false,
  );

  protected readonly visibleChats = computed(() => {
    const term = this.searchText().trim().toLowerCase();
    if (!term) return this.chats();
    return this.chats().filter((chat) =>
      `${chat.customer_name ?? ''} ${chat.phone_number}`.toLowerCase().includes(term),
    );
  });

  /** Changes when a chat is opened or gets a message, not on every refetch. */
  private readonly newest = computed(() => this.chat()?.messages.at(-1)?.id);

  constructor() {
    afterRenderEffect(() => {
      this.newest();
      const list = this.thread()?.nativeElement;
      if (list) list.scrollTop = list.scrollHeight;
    });
  }

  ngOnInit(): void {
    this.search.valueChanges
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe((value) => this.searchText.set(value));
    // A message arrived or was answered; after a dropped socket anything may have changed.
    this.realtime.subscribeTo('whatsapp');
    merge(
      this.realtime.messages$.pipe(map((message) => message.type === 'whatsapp.changed')),
      this.realtime.reconnected$.pipe(map(() => true)),
    )
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe((changed) => {
        if (changed) this.refresh();
      });
    this.refresh();
  }

  protected open(id: string): void {
    if (id !== this.selectedId()) {
      this.selectedId.set(id);
      this.chat.set(null);
      this.draft.reset();
    }
    this.loadChat(id);
  }

  protected onEnter(event: Event): void {
    if ((event as KeyboardEvent).shiftKey) return;
    event.preventDefault();
    this.send();
  }

  protected send(): void {
    const id = this.selectedId();
    const body = this.draft.value.trim();
    if (!id || !body || this.sending()) return;
    this.sending.set(true);
    this.service.reply(id, body).subscribe({
      next: (message) => {
        this.sending.set(false);
        if (message.status === 'failed') {
          this.notify.error('WhatsApp did not accept the message. Check Settings → WhatsApp.');
        } else if (id === this.selectedId()) {
          this.draft.reset();
        }
        this.refresh();
      },
      error: (error) => {
        this.sending.set(false);
        this.notify.error(errorMessageFor(error));
      },
    });
  }

  protected togglePaused(current: WhatsAppConversationResponse): void {
    this.switching.set(true);
    this.service.setAssistantPaused(current.id, !current.assistant_paused).subscribe({
      next: () => {
        this.switching.set(false);
        this.refresh();
      },
      error: (error) => {
        this.switching.set(false);
        this.notify.error(errorMessageFor(error));
      },
    });
  }

  private refresh(): void {
    this.service.list().subscribe({
      next: (chats) => {
        this.chats.set(chats);
        this.loaded.set(true);
      },
      error: (error) => {
        this.loaded.set(true);
        this.notify.error(errorMessageFor(error));
      },
    });
    const id = this.selectedId();
    if (id) this.loadChat(id);
  }

  private loadChat(id: string): void {
    this.service.get(id).subscribe({
      next: (chat) => {
        // A slower answer for a chat that is no longer open is dropped.
        if (id === this.selectedId()) this.chat.set(chat);
      },
      error: (error) => this.notify.error(errorMessageFor(error)),
    });
  }
}
