import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Subject, of, throwError } from 'rxjs';
import {
  AuthTokenStore,
  NotifyService,
  WebSocketService,
  WhatsAppInboxService,
} from '@lpg/shared/data-access';
import { WhatsAppInbox } from './whatsapp-inbox';

describe('WhatsAppInbox', () => {
  const summary = {
    id: 'c1',
    phone_number: '+919876543210',
    customer_id: 'cust-1',
    customer_name: 'Meena Rao',
    last_message: 'Where is my cylinder?',
    last_sender: 'customer' as const,
    last_message_at: '2026-12-31T10:00:00Z',
    assistant_paused: false,
    unread_count: 2,
  };
  const chat = {
    id: 'c1',
    phone_number: '+919876543210',
    customer_id: 'cust-1',
    customer_name: 'Meena Rao',
    assistant_paused: false,
    reply_until: '2027-01-01T10:00:00Z' as string | null,
    messages: [
      { id: 'm1', sender: 'customer', body: 'Hi', status: 'received', created_at: '2026-12-31' },
      { id: 'm2', sender: 'assistant', body: 'Hello!', status: 'sent', created_at: '2026-12-31' },
    ],
  };

  function create(options: { permissions?: string[]; chat?: object } = {}) {
    const service = {
      list: jest.fn(() => of([summary])),
      get: jest.fn(() => of(options.chat ?? chat)),
      reply: jest.fn(() => of({ status: 'sent' })),
      setAssistantPaused: jest.fn(() => of(undefined)),
      markRead: jest.fn(() => of(undefined)),
      unread: jest.fn(() => of({ messages: 0, latest: null })),
    };
    const messages$ = new Subject<{ type: string }>();
    const notify = { error: jest.fn() };
    const permissions = new Set(options.permissions ?? ['whatsapp:read', 'whatsapp:reply']);
    TestBed.configureTestingModule({
      imports: [WhatsAppInbox],
      providers: [
        provideRouter([]),
        { provide: WhatsAppInboxService, useValue: service },
        { provide: NotifyService, useValue: notify },
        { provide: AuthTokenStore, useValue: { principal: () => ({ permissions }) } },
        {
          provide: WebSocketService,
          useValue: { subscribeTo: jest.fn(), messages$, reconnected$: new Subject<void>() },
        },
      ],
    });
    const fixture = TestBed.createComponent(WhatsAppInbox);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    const openChat = () => {
      element.querySelector<HTMLButtonElement>('.chat-row')?.click();
      fixture.detectChanges();
    };
    const button = (label: string) =>
      [...element.querySelectorAll('button')].find((b) => b.textContent?.trim() === label);
    const component = fixture.componentInstance as unknown as {
      draft: { setValue(v: string): void; value: string };
      send(): void;
    };
    return { fixture, element, service, notify, messages$, openChat, button, component };
  }

  it('lists chats and shows who wrote each message', () => {
    const { element, openChat } = create();
    expect(element.textContent).toContain('Meena Rao');
    openChat();
    const who = [...element.querySelectorAll('.bubble__who')].map((e) => e.textContent?.trim());
    expect(who).toEqual(['AI assistant']);
  });

  it('sends a reply and clears the box', () => {
    const { component, service, openChat } = create();
    openChat();
    component.draft.setValue('  On its way ');
    component.send();
    expect(service.reply).toHaveBeenCalledWith('c1', 'On its way');
    expect(component.draft.value).toBe('');
  });

  it('keeps the text when the reply is refused', () => {
    const { component, service, notify, openChat } = create();
    service.reply.mockReturnValue(throwError(() => new Error('nope')));
    openChat();
    component.draft.setValue('Hello');
    component.send();
    expect(notify.error).toHaveBeenCalled();
    expect(component.draft.value).toBe('Hello');
  });

  it('takes a chat over from the assistant', () => {
    const { service, openChat, button } = create();
    openChat();
    button('Take over')?.click();
    expect(service.setAssistantPaused).toHaveBeenCalledWith('c1', true);
  });

  it('offers no reply once the 24 hours have passed', () => {
    const { element, openChat } = create({ chat: { ...chat, reply_until: null } });
    openChat();
    expect(element.querySelector('textarea')).toBeNull();
    expect(element.textContent).toContain('within 24 hours');
  });

  it('lets someone without whatsapp:reply only read', () => {
    const { element, openChat, button } = create({ permissions: ['whatsapp:read'] });
    openChat();
    expect(element.querySelector('textarea')).toBeNull();
    expect(button('Take over')).toBeUndefined();
  });

  it('refetches when a message arrives', () => {
    const { service, messages$, openChat } = create();
    openChat();
    messages$.next({ type: 'notification.new' });
    expect(service.list).toHaveBeenCalledTimes(1);
    messages$.next({ type: 'whatsapp.changed' });
    expect(service.list).toHaveBeenCalledTimes(2);
    expect(service.get).toHaveBeenCalledTimes(2);
  });

  it('filters to the chats with staff, and says when none match', () => {
    const { fixture, element, button } = create();
    button('With staff')?.click();
    fixture.detectChanges();
    expect(element.querySelector('.chat-row')).toBeNull();
    expect(element.textContent).toContain('No chat matches');
  });

  it('groups messages under one day line and one name', () => {
    const { element, openChat } = create({
      chat: { ...chat, messages: [...chat.messages, { ...chat.messages[1], id: 'm3' }] },
    });
    openChat();
    expect(element.querySelectorAll('.day')).toHaveLength(1);
    expect(element.querySelectorAll('.bubble__who')).toHaveLength(1);
  });

  it('goes back to the list from an open chat', () => {
    const { fixture, element, openChat } = create();
    openChat();
    element.querySelector<HTMLButtonElement>('[aria-label="Back to chats"]')?.click();
    fixture.detectChanges();
    expect(element.textContent).toContain('Choose a chat');
  });

  it('offers to try again when a chat does not load', () => {
    const { element, service, openChat, button } = create();
    service.get.mockReturnValueOnce(throwError(() => new Error('nope')));
    openChat();
    expect(element.textContent).toContain('This chat did not load');
    button('Try again')?.click();
    expect(service.get).toHaveBeenCalledTimes(2);
  });

  it('shows the unread count, and marks a chat read once when it is opened', () => {
    const { fixture, element, service, messages$, openChat } = create();
    expect(element.querySelector('.count')?.textContent?.trim()).toBe('2');
    openChat();
    messages$.next({ type: 'whatsapp.changed' });
    fixture.detectChanges();
    expect(service.markRead).toHaveBeenCalledTimes(1);
    expect(service.markRead).toHaveBeenCalledWith('c1', '2026-12-31');
  });

  const menuChat = (reply_until: string | null) => ({
    ...chat,
    reply_until,
    messages: [{ ...chat.messages[1], body: 'How can we help?\n▫️ Book a refill' }],
  });

  it('draws menu choices as buttons that start a reply', () => {
    const { element, openChat, button, component } = create({
      chat: menuChat('2027-01-01T10:00:00Z'),
    });
    openChat();
    expect(element.querySelector('.bubble__body')?.textContent).not.toContain('▫️');
    button('Book a refill')?.click();
    expect(component.draft.value).toBe('Book a refill');
  });

  it('shows the choices as plain rows when no reply is possible', () => {
    const { element, openChat, button } = create({ chat: menuChat(null) });
    openChat();
    expect(element.querySelector('.option')?.textContent?.trim()).toBe('Book a refill');
    expect(button('Book a refill')).toBeUndefined();
  });
});
