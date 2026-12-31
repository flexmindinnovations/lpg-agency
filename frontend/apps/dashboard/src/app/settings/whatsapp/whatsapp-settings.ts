import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ButtonDirective } from 'primeng/button';
import { InputText } from 'primeng/inputtext';
import { Message } from 'primeng/message';
import { ToggleSwitch } from 'primeng/toggleswitch';
import { ConfirmationService, MessageService } from 'primeng/api';
import { HeaderTitlePortalDirective } from '@lpg/shared/ui/app-shell';
import { FormFieldComponent, PageHeaderComponent, SectionCardComponent } from '@lpg/shared/ui';
import { WhatsAppSettingsService, type WhatsAppSettingsResponse } from '@lpg/shared/data-access';

/** Meta ids (phone number id, business account id) are plain digit strings. */
const META_ID_PATTERN = /^\s*\d{5,25}\s*$/;

/**
 * The agency's own WhatsApp Business setup (ADR-080). Each agency connects its
 * own number through Meta's WhatsApp Cloud API, so the number id, access token
 * and app secret are entered here rather than set on the server. The token and
 * secret are write-only: once saved they are never shown again, only "saved".
 * The callback URL and verify token are shown for copying into Meta.
 */
@Component({
  selector: 'lpg-whatsapp-settings',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    ButtonDirective,
    InputText,
    Message,
    ToggleSwitch,
    FormFieldComponent,
    HeaderTitlePortalDirective,
    PageHeaderComponent,
    SectionCardComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <ng-template lpgHeaderTitlePortal>
      <lpg-page-header
        title="WhatsApp"
        subtitle="Your WhatsApp Business number, so customers can order and ask questions on WhatsApp."
      />
    </ng-template>

    <div class="wa">
      @if (settings(); as current) {
        @switch (current.source) {
          @case ('agency') {
            @if (current.enabled) {
              <p-message severity="success">
                Connected. Customers who message your WhatsApp number get answers from the
                assistant.
              </p-message>
            } @else {
              <p-message severity="warn">
                Saved but switched off. Messages to your number are ignored until you turn it on.
              </p-message>
            }
          }
          @case ('platform') {
            <p-message severity="info">
              No setup saved. The platform's shared number is available; it answers only if it is
              linked to your agency and WhatsApp Assistant Enabled is on under Settings &rarr;
              Configuration. Save your own below to use your agency's number instead.
            </p-message>
          }
          @default {
            <p-message severity="warn">
              WhatsApp is not set up. Save your details below to let customers message your agency
              on WhatsApp.
            </p-message>
          }
        }
      }

      <form [formGroup]="form" (ngSubmit)="save()" novalidate>
        <lpg-section-card heading="Meta WhatsApp details" class="wa__card">
          <p class="wa__lede">
            In <strong>Meta for Developers</strong>, open your app and go to
            <strong>WhatsApp &rarr; API Setup</strong>. The values below come from there and from
            <strong>App settings &rarr; Basic</strong>.
          </p>
          <div class="wa__grid">
            <lpg-form-field
              label="Phone number ID"
              for="wa-phone-number-id"
              [control]="form.controls.phone_number_id"
              [hint]="
                settings()?.configured
                  ? 'Saved. Leave blank to keep it.'
                  : 'A long number from API Setup. It is not your phone number.'
              "
              [messages]="{ pattern: 'The phone number ID is digits only.' }"
            >
              <input
                pInputText
                id="wa-phone-number-id"
                formControlName="phone_number_id"
                inputmode="numeric"
                autocomplete="off"
                spellcheck="false"
                [fluid]="true"
              />
            </lpg-form-field>
            <lpg-form-field
              label="Business account ID"
              for="wa-waba-id"
              [control]="form.controls.waba_id"
              [optional]="true"
              [hint]="'Optional. Shown next to the phone number ID in API Setup.'"
              [messages]="{ pattern: 'The account ID is digits only.' }"
            >
              <input
                pInputText
                id="wa-waba-id"
                formControlName="waba_id"
                inputmode="numeric"
                autocomplete="off"
                spellcheck="false"
                [fluid]="true"
              />
            </lpg-form-field>
            <lpg-form-field
              label="Access token"
              for="wa-access-token"
              [control]="form.controls.access_token"
              [optional]="settings()?.has_access_token ?? false"
              [hint]="
                settings()?.has_access_token
                  ? 'Saved. Leave blank to keep it.'
                  : 'Use a permanent token from a System User. The temporary one expires in a day.'
              "
            >
              <input
                pInputText
                id="wa-access-token"
                type="password"
                formControlName="access_token"
                autocomplete="new-password"
                [fluid]="true"
              />
            </lpg-form-field>
            <lpg-form-field
              label="App secret"
              for="wa-app-secret"
              [control]="form.controls.app_secret"
              [optional]="settings()?.has_app_secret ?? false"
              [hint]="
                settings()?.has_app_secret
                  ? 'Saved. Leave blank to keep it.'
                  : 'App settings → Basic → App secret. Used to check that messages really come from Meta.'
              "
            >
              <input
                pInputText
                id="wa-app-secret"
                type="password"
                formControlName="app_secret"
                autocomplete="new-password"
                [fluid]="true"
              />
            </lpg-form-field>
          </div>
          <div class="wa__switch">
            <p-toggleswitch formControlName="enabled" inputId="wa-enabled" />
            <label for="wa-enabled">Answer customers on WhatsApp</label>
          </div>
          @if (testResult(); as result) {
            <p-message [severity]="result.ok ? 'success' : 'error'">
              {{ result.message }}
              @if (result.ok && result.display_phone_number) {
                {{ result.verified_name }} {{ result.display_phone_number }}
              }
            </p-message>
          }
          <div class="modal-actions">
            @if (settings()?.configured) {
              <button
                pButton
                type="button"
                severity="secondary"
                [outlined]="true"
                [disabled]="testing()"
                (click)="test()"
              >
                @if (testing()) {
                  <i class="pi pi-spin pi-spinner"></i>
                }
                Test connection
              </button>
              <button
                pButton
                type="button"
                severity="danger"
                [text]="true"
                (click)="confirmRemove()"
              >
                Remove setup
              </button>
            }
            <button pButton type="submit" [disabled]="saving() || form.pristine">
              @if (saving()) {
                <i class="pi pi-spin pi-spinner"></i>
              }
              Save
            </button>
          </div>
        </lpg-section-card>
      </form>

      @if (callbackUrl(); as url) {
        <lpg-section-card heading="Webhook" class="wa__card">
          <p class="wa__lede">
            The webhook is how Meta hands us your customers' messages. In Meta, open
            <strong>WhatsApp &rarr; Configuration &rarr; Webhook &rarr; Edit</strong> and enter:
          </p>
          <ol class="wa__steps">
            <li>
              <strong>Callback URL</strong> — this agency's own address:
              <code class="wa__url">{{ url }}</code>
              <button
                pButton
                type="button"
                size="small"
                severity="secondary"
                [outlined]="true"
                (click)="copy(url)"
              >
                Copy
              </button>
            </li>
            <li>
              <strong>Verify token</strong>:
              <code class="wa__url">{{ settings()?.verify_token }}</code>
              <button
                pButton
                type="button"
                size="small"
                severity="secondary"
                [outlined]="true"
                (click)="copy(settings()?.verify_token ?? '')"
              >
                Copy
              </button>
            </li>
            <li>
              Click <strong>Verify and save</strong>, then under
              <strong>Webhook fields</strong> subscribe to <code>messages</code>.
            </li>
          </ol>
          <div class="modal-actions">
            <button
              pButton
              type="button"
              severity="secondary"
              [outlined]="true"
              [disabled]="rotating()"
              (click)="confirmRotate()"
            >
              Issue a new URL and token
            </button>
          </div>
        </lpg-section-card>
      }
    </div>
  `,
  styles: [
    `
      .wa {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-lg);
        padding-block-end: var(--spacing-xl);
      }
      .wa__card {
        inline-size: 100%;
        max-inline-size: none;
      }
      .wa__lede {
        margin: 0 0 var(--spacing-md);
        color: var(--color-text-secondary);
        font-size: var(--typography-body-small-font-size);
      }
      .wa__grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(16rem, 1fr));
        /* Inputs line up on one row even when a hint wraps further. */
        align-items: start;
        gap: var(--spacing-md);
      }
      .wa__switch {
        display: flex;
        align-items: center;
        gap: var(--spacing-sm);
        margin-block: var(--spacing-md);
      }
      .wa__steps {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-md);
        margin: 0 0 var(--spacing-md);
        padding-inline-start: var(--spacing-lg);
        font-size: var(--typography-body-small-font-size);
      }
      .wa__url {
        display: block;
        margin-block: var(--spacing-xs);
        word-break: break-all;
      }
    `,
  ],
})
export class WhatsAppSettings implements OnInit {
  private readonly service = inject(WhatsAppSettingsService);
  private readonly messages = inject(MessageService);
  private readonly confirmation = inject(ConfirmationService);
  private readonly fb = inject(FormBuilder);

  protected readonly settings = signal<WhatsAppSettingsResponse | null>(null);
  protected readonly saving = signal(false);
  protected readonly testing = signal(false);
  protected readonly rotating = signal(false);
  protected readonly testResult = signal<{
    ok: boolean;
    message: string;
    display_phone_number?: string;
    verified_name?: string;
  } | null>(null);

  /** Full address to register in Meta: the site's own origin plus the agency's path. */
  protected readonly callbackUrl = computed(() => {
    const path = this.settings()?.webhook_path;
    return path ? `${window.location.origin}${path}` : '';
  });

  readonly form = this.fb.nonNullable.group({
    phone_number_id: ['', Validators.pattern(META_ID_PATTERN)],
    waba_id: ['', Validators.pattern(/^\s*(\d{5,25})?\s*$/)],
    access_token: [''],
    app_secret: [''],
    enabled: [true],
  });

  ngOnInit(): void {
    this.reload();
  }

  protected save(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const { phone_number_id, waba_id, access_token, app_secret, enabled } = this.form.getRawValue();
    this.saving.set(true);
    this.service
      .save({
        phone_number_id: phone_number_id.trim(),
        // Untouched stays out of the request so the saved value is kept; an empty box clears it.
        ...(this.form.controls.waba_id.dirty ? { waba_id: waba_id.trim() } : {}),
        access_token: access_token.trim(),
        app_secret: app_secret.trim(),
        enabled,
      })
      .subscribe({
        next: (saved) => {
          this.saving.set(false);
          this.testResult.set(null);
          this.apply(saved);
          this.messages.add({
            severity: 'success',
            summary: 'Saved',
            detail: saved.verify_token
              ? 'Now add the callback URL and verify token in Meta.'
              : 'WhatsApp setup saved.',
          });
        },
        // Server validation (bad number id, missing secret, number already used) is toasted globally.
        error: () => this.saving.set(false),
      });
  }

  protected test(): void {
    this.testing.set(true);
    this.service.test().subscribe({
      next: (result) => {
        this.testing.set(false);
        this.testResult.set(result);
      },
      error: () => this.testing.set(false),
    });
  }

  protected confirmRemove(): void {
    this.confirmation.confirm({
      header: 'Remove WhatsApp setup?',
      message:
        'Customers will no longer get answers on your WhatsApp number from this system until you set it up again.',
      acceptLabel: 'Remove',
      rejectLabel: 'Cancel',
      acceptButtonStyleClass: 'p-button-danger',
      accept: () =>
        this.service.remove().subscribe({
          next: () => {
            this.testResult.set(null);
            this.reload();
            this.messages.add({ severity: 'success', summary: 'WhatsApp setup removed' });
          },
        }),
    });
  }

  protected confirmRotate(): void {
    this.confirmation.confirm({
      header: 'Issue a new URL and token?',
      message:
        'The current callback URL and verify token stop working at once. Update the webhook in Meta with the new pair, or customers will get no answers.',
      acceptLabel: 'Issue new URL',
      rejectLabel: 'Cancel',
      accept: () => {
        this.rotating.set(true);
        this.service.rotateWebhook().subscribe({
          next: (rotated) => {
            this.rotating.set(false);
            this.apply(rotated);
          },
          error: () => this.rotating.set(false),
        });
      },
    });
  }

  protected copy(value: string): void {
    void navigator.clipboard
      ?.writeText(value)
      .then(() => this.messages.add({ severity: 'success', summary: 'Copied' }));
  }

  private reload(): void {
    this.service
      .get()
      .subscribe({ next: (current) => this.apply(current), error: () => undefined });
  }

  private apply(current: WhatsAppSettingsResponse): void {
    this.settings.set(current);
    this.form.reset({
      phone_number_id: '',
      waba_id: current.waba_id ?? '',
      access_token: '',
      app_secret: '',
      enabled: current.configured ? (current.enabled ?? true) : true,
    });
    // Nothing saved yet: the number, token and secret are all needed.
    const { phone_number_id, access_token, app_secret } = this.form.controls;
    phone_number_id.setValidators(
      current.configured
        ? [Validators.pattern(META_ID_PATTERN)]
        : [Validators.required, Validators.pattern(META_ID_PATTERN)],
    );
    access_token.setValidators(current.has_access_token ? [] : [Validators.required]);
    app_secret.setValidators(current.has_app_secret ? [] : [Validators.required]);
    phone_number_id.updateValueAndValidity();
    access_token.updateValueAndValidity();
    app_secret.updateValueAndValidity();
  }
}
