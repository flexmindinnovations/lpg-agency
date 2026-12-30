import { DOCUMENT } from '@angular/common';
import { ChangeDetectionStrategy, Component, OnDestroy, OnInit, inject } from '@angular/core';
import { Meta, DomSanitizer, type SafeUrl } from '@angular/platform-browser';
import { ActivatedRoute } from '@angular/router';
import { ButtonDirective } from 'primeng/button';
import { customerAppIntentUrl, isOrderId } from './customer-app-link';

/**
 * Where `/app/orders/<id>` lands in a browser (feature 88, task 12). On a
 * phone with the customer app, Android opens the app instead and this page is
 * never shown. Here only when the app is not installed, when the link was
 * opened on a computer, or from inside another app's browser.
 *
 * Public and static: it asks the server nothing and shows nothing about the
 * order, so an address someone made up reveals nothing.
 */
@Component({
  selector: 'lpg-open-app',
  standalone: true,
  imports: [ButtonDirective],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="open-app">
      <div class="open-app__content">
        <i class="pi pi-mobile open-app__icon" aria-hidden="true"></i>
        <h1 class="open-app__title">Open this in the LPG Customer app</h1>
        <p class="open-app__desc">
          This link opens your order in the LPG Customer app. If the app did not open by itself,
          open this link on the phone where the app is installed.
        </p>
        @if (intentUrl) {
          <a pButton class="open-app__action" [href]="intentUrl">Open the app</a>
        }
        <p class="open-app__hint">
          Do not have the app yet? Ask your gas agency to send it to you.
        </p>
      </div>
    </main>
  `,
  styles: [
    `
      :host {
        display: block;
        min-block-size: 100vh;
      }

      .open-app {
        display: flex;
        align-items: center;
        justify-content: center;
        min-block-size: 100vh;
        padding: var(--spacing-lg);
      }

      .open-app__content {
        display: flex;
        flex-direction: column;
        align-items: center;
        text-align: center;
        gap: var(--spacing-sm);
        inline-size: 100%;
        max-inline-size: 30rem;
      }

      .open-app__icon {
        font-size: 2.5rem;
        color: var(--color-text-secondary);
        margin-block-end: var(--spacing-sm);
      }

      .open-app__title {
        font-size: var(--typography-heading1-font-size);
        font-weight: var(--typography-heading1-font-weight);
        letter-spacing: -0.025em;
        margin: 0;
      }

      .open-app__desc,
      .open-app__hint {
        color: var(--color-text-secondary);
        font-size: var(--typography-body-font-size);
        margin: 0;
      }

      .open-app__action {
        margin-block-start: var(--spacing-md);
      }
    `,
  ],
})
export class OpenAppPage implements OnInit, OnDestroy {
  private readonly route = inject(ActivatedRoute);
  private readonly document = inject(DOCUMENT);
  private readonly meta = inject(Meta);
  private readonly sanitizer = inject(DomSanitizer);
  private readonly noIndex = { name: 'robots', content: 'noindex' };

  /** The "Open the app" button's address: only on Android, and only for a well-formed order id. */
  protected intentUrl: SafeUrl | null = null;

  ngOnInit(): void {
    this.meta.addTag(this.noIndex);

    const orderId = this.route.snapshot.paramMap.get('orderId');
    const onAndroid = /Android/i.test(this.document.defaultView?.navigator.userAgent ?? '');
    if (onAndroid && isOrderId(orderId)) {
      // Built only from a checked id and this page's own host, so it is safe to
      // let through Angular's URL check (which does not know the intent: scheme).
      this.intentUrl = this.sanitizer.bypassSecurityTrustUrl(
        customerAppIntentUrl(this.document.location.host, orderId),
      );
    }
  }

  ngOnDestroy(): void {
    this.meta.removeTag(`name="${this.noIndex.name}"`);
  }
}
