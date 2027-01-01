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
import { fromEvent, map, merge } from 'rxjs';
import { ButtonDirective } from 'primeng/button';
import { IconField } from 'primeng/iconfield';
import { InputIcon } from 'primeng/inputicon';
import { InputText } from 'primeng/inputtext';
import { Textarea } from 'primeng/textarea';
import { Tooltip } from 'primeng/tooltip';
import { HeaderTitlePortalDirective } from '@lpg/shared/ui/app-shell';
import {
  EmptyStateComponent,
  PageHeaderComponent,
  SkeletonComponent,
  ToggleGroupComponent,
  type ToggleOption,
} from '@lpg/shared/ui';
import {
  AuthTokenStore,
  NotifyService,
  WebSocketService,
  WhatsAppInboxService,
  WhatsAppUnreadStore,
  errorMessageFor,
  type WhatsAppConversationResponse,
  type WhatsAppConversationSummaryResponse,
} from '@lpg/shared/data-access';
import {
  TextSegment,
  dayLabel,
  formatSegments,
  initials,
  listTime,
  splitOptions,
} from './chat-format';

type ChatFilter = 'all' | 'unanswered' | 'staff';
type Message = WhatsAppConversationResponse['messages'][number];

/** A message as the thread draws it. */
interface ThreadItem {
  message: Message;
  /** Set on the first message of a day. */
  day: string | null;
  /** First of a run from the same writer: it carries the name and the tail. */
  first: boolean;
  segments: TextSegment[];
  /** The menu choices sent with the assistant's message. */
  options: string[];
}

/**
 * The agency's WhatsApp chats (ADR-087), laid out as a messenger: the chats on
 * one side, the open one on the other (one at a time on a phone). A staff reply
 * pauses the assistant for that chat until it is resumed here.
 */
@Component({
  selector: 'lpg-whatsapp-inbox',
  standalone: true,
  imports: [
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    ButtonDirective,
    IconField,
    InputIcon,
    InputText,
    Textarea,
    Tooltip,
    EmptyStateComponent,
    HeaderTitlePortalDirective,
    PageHeaderComponent,
    SkeletonComponent,
    ToggleGroupComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './whatsapp-inbox.html',
  styleUrl: './whatsapp-inbox.css',
})
export class WhatsAppInbox implements OnInit {
  private readonly service = inject(WhatsAppInboxService);
  private readonly tokenStore = inject(AuthTokenStore);
  private readonly realtime = inject(WebSocketService);
  private readonly notify = inject(NotifyService);
  private readonly unread = inject(WhatsAppUnreadStore);
  /** Per chat, the newest customer message already reported as seen. */
  private readonly seen = new Map<string, string>();
  private readonly destroyRef = inject(DestroyRef);
  private readonly thread = viewChild<ElementRef<HTMLElement>>('thread');
  private readonly composer = viewChild<ElementRef<HTMLTextAreaElement>>('composer');

  protected readonly initials = initials;
  protected readonly listTime = listTime;
  protected readonly filters: readonly ToggleOption<ChatFilter>[] = [
    { value: 'all', label: 'All' },
    { value: 'unanswered', label: 'Unanswered' },
    { value: 'staff', label: 'With staff' },
  ];

  protected readonly search = new FormControl('', { nonNullable: true });
  protected readonly draft = new FormControl('', { nonNullable: true });
  private readonly searchText = signal('');

  protected readonly filter = signal<ChatFilter>('all');
  protected readonly chats = signal<WhatsAppConversationSummaryResponse[]>([]);
  protected readonly loaded = signal(false);
  protected readonly listError = signal<string | null>(null);
  protected readonly selectedId = signal<string | null>(null);
  protected readonly chat = signal<WhatsAppConversationResponse | null>(null);
  protected readonly chatError = signal<string | null>(null);
  protected readonly sending = signal(false);
  protected readonly switching = signal(false);

  protected readonly canReply = computed(
    () => this.tokenStore.principal()?.permissions.has('whatsapp:reply') ?? false,
  );

  protected readonly visibleChats = computed(() => {
    const term = this.searchText().trim().toLowerCase();
    const filter = this.filter();
    return this.chats().filter(
      (chat) =>
        (filter !== 'unanswered' || chat.last_sender === 'customer') &&
        (filter !== 'staff' || chat.assistant_paused) &&
        `${chat.customer_name ?? ''} ${chat.phone_number}`.toLowerCase().includes(term),
    );
  });

  protected readonly items = computed<ThreadItem[]>(() => {
    let day = '';
    let writer = '';
    return (this.chat()?.messages ?? []).map((message) => {
      const nextDay = dayLabel(message.created_at);
      const nextWriter = `${message.sender}:${message.sender_name ?? ''}`;
      const { text, options } =
        message.sender === 'assistant'
          ? splitOptions(message.body)
          : { text: message.body, options: [] };
      const item: ThreadItem = {
        message,
        day: nextDay === day ? null : nextDay,
        first: nextDay !== day || nextWriter !== writer,
        segments: formatSegments(text),
        options,
      };
      day = nextDay;
      writer = nextWriter;
      return item;
    });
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
    // A chat left open in a background tab counts as seen when the tab returns.
    fromEvent(document, 'visibilitychange')
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(() => this.markSeen());
    this.refresh();
  }

  protected open(id: string): void {
    if (id !== this.selectedId()) {
      this.selectedId.set(id);
      this.chat.set(null);
      this.draft.reset();
    }
    this.chatError.set(null);
    this.loadChat(id);
  }

  /** Back to the list, on a phone. */
  protected close(): void {
    this.selectedId.set(null);
    this.chat.set(null);
  }

  protected onEnter(event: Event): void {
    if ((event as KeyboardEvent).shiftKey) return;
    event.preventDefault();
    this.send();
  }

  /** Starts a reply with the words of a menu choice. */
  protected useOption(option: string): void {
    this.draft.setValue(option);
    this.composer()?.nativeElement.focus();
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

  protected refresh(): void {
    this.service.list().subscribe({
      next: (chats) => {
        this.chats.set(chats);
        this.listError.set(null);
        this.loaded.set(true);
      },
      error: (error) => this.fail(this.listError, this.loaded() && !this.listError(), error),
    });
    const id = this.selectedId();
    if (id) this.loadChat(id);
  }

  protected loadChat(id: string): void {
    this.service.get(id).subscribe({
      next: (chat) => {
        // A slower answer for a chat that is no longer open is dropped.
        if (id !== this.selectedId()) return;
        this.chat.set(chat);
        this.chatError.set(null);
        this.markSeen();
      },
      error: (error) => {
        if (id === this.selectedId()) this.fail(this.chatError, this.chat() !== null, error);
      },
    });
  }

  /** Reports the open chat as read, once for each new customer message. */
  private markSeen(): void {
    const chat = this.chat();
    if (!chat || document.visibilityState === 'hidden') return;
    const newest = [...chat.messages].reverse().find((m) => m.sender === 'customer')?.created_at;
    if (!newest || this.seen.get(chat.id) === newest) return;
    this.seen.set(chat.id, newest);
    this.service.markRead(chat.id, newest).subscribe({
      next: () => {
        this.chats.update((chats) =>
          chats.map((c) => (c.id === chat.id ? { ...c, unread_count: 0 } : c)),
        );
        this.unread.refresh();
      },
      // Tried again the next time the chat loads.
      error: () => this.seen.delete(chat.id),
    });
  }

  /** Keeps what is already on screen and toasts; otherwise shows it in place. */
  private fail(place: { set(message: string): void }, hasContent: boolean, error: unknown): void {
    this.loaded.set(true);
    if (hasContent) this.notify.error(errorMessageFor(error));
    else place.set(errorMessageFor(error));
  }
}
