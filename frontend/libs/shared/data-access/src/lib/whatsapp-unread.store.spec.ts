import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { WhatsAppInboxService } from './whatsapp-inbox.service';
import { WhatsAppUnreadStore } from './whatsapp-unread.store';

describe('WhatsAppUnreadStore', () => {
  const latest = (at: string) => ({ conversation_id: 'c1', name: 'Meena', at });

  function create() {
    const unread = jest.fn();
    TestBed.configureTestingModule({
      providers: [{ provide: WhatsAppInboxService, useValue: { unread } }],
    });
    const store = TestBed.inject(WhatsAppUnreadStore);
    const arrived = jest.fn();
    store.arrived$.subscribe(arrived);
    const load = (messages: number, at?: string) => {
      unread.mockReturnValue(of({ messages, latest: at ? latest(at) : null }));
      store.refresh();
    };
    return { store, unread, arrived, load };
  }

  it('counts what is waiting without announcing it on the first fetch', () => {
    const { store, arrived, load } = create();
    load(3, '2026-12-31T10:00:00Z');
    expect(store.count()).toBe(3);
    expect(arrived).not.toHaveBeenCalled();
  });

  it('announces each newer message once', () => {
    const { arrived, load } = create();
    load(0);
    load(1, '2026-12-31T10:00:00Z');
    load(1, '2026-12-31T10:00:00Z');
    load(0);
    load(1, '2026-12-31T09:00:00Z');
    expect(arrived).toHaveBeenCalledTimes(1);
  });

  it('keeps the last number when a fetch fails', () => {
    const { store, unread, load } = create();
    load(2, '2026-12-31T10:00:00Z');
    unread.mockReturnValue(throwError(() => new Error('offline')));
    store.refresh();
    expect(store.count()).toBe(2);
  });
});
