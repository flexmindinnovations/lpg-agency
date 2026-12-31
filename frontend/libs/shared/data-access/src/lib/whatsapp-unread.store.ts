import { Injectable, Injector, inject, signal } from '@angular/core';
import { Subject } from 'rxjs';
import type { WhatsAppLatestUnreadResponse } from './generated/models/whats-app-latest-unread-response';
import { WhatsAppInboxService } from './whatsapp-inbox.service';

/**
 * WhatsApp messages staff have not seen: the number behind the sidebar badge,
 * and a signal when a new one arrives. Held in memory only; a failed fetch
 * keeps the last known number.
 */
@Injectable({ providedIn: 'root' })
export class WhatsAppUnreadStore {
  // Resolved on first use, so a screen that only reads the count does not
  // need the HTTP stack set up.
  private readonly injector = inject(Injector);
  private readonly countSignal = signal(0);
  private readonly arrivals = new Subject<WhatsAppLatestUnreadResponse>();
  /** Time of the newest unread message seen so far; `null` before the first fetch. */
  private newest: number | null = null;

  readonly count = this.countSignal.asReadonly();
  /** A message newer than any counted before. Not sent for what was already waiting. */
  readonly arrived$ = this.arrivals.asObservable();

  refresh(): void {
    this.injector
      .get(WhatsAppInboxService)
      .unread()
      .subscribe({
        next: ({ messages, latest }) => {
          this.countSignal.set(messages);
          const at = latest ? Date.parse(latest.at) : 0;
          if (latest && this.newest !== null && at > this.newest) this.arrivals.next(latest);
          this.newest = Math.max(at, this.newest ?? 0);
        },
        error: () => undefined,
      });
  }
}
