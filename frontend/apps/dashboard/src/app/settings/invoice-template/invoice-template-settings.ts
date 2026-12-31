import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  OnInit,
  inject,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';
import { Observable, map, tap } from 'rxjs';
import { MessageService } from 'primeng/api';
import { ButtonDirective } from 'primeng/button';
import { InputText } from 'primeng/inputtext';
import { Select } from 'primeng/select';
import { ToggleSwitch } from 'primeng/toggleswitch';
import { HeaderTitlePortalDirective } from '@lpg/shared/ui/app-shell';
import {
  DocumentUploadComponent,
  FormFieldComponent,
  PageHeaderComponent,
  SectionCardComponent,
  safeFrameUrl,
} from '@lpg/shared/ui';
import {
  InvoiceTemplateService,
  type InvoiceImage,
  type InvoiceTemplateChoices,
  type InvoiceTemplateResponse,
} from '@lpg/shared/data-access';

type Layout = NonNullable<InvoiceTemplateChoices['domestic_layout']>;
type CustomerKind = 'domestic' | 'business';

const COLOUR_PATTERN = /^#[0-9a-fA-F]{6}$/;
const MAX_IMAGE_BYTES = 2 * 1024 * 1024;

/**
 * How the agency's invoices look (ADR-086). The particulars a GST invoice must
 * carry are always printed, so only presentation is offered here.
 */
@Component({
  selector: 'lpg-invoice-template-settings',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    ButtonDirective,
    InputText,
    Select,
    ToggleSwitch,
    DocumentUploadComponent,
    FormFieldComponent,
    HeaderTitlePortalDirective,
    PageHeaderComponent,
    SectionCardComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <ng-template lpgHeaderTitlePortal>
      <lpg-page-header
        title="Invoice Template"
        subtitle="How your invoice PDFs look. GST details are always printed."
      />
    </ng-template>

    <div class="template">
      <div class="template__settings">
        <form [formGroup]="form" (ngSubmit)="save()" novalidate class="template__settings">
          <lpg-section-card heading="Layout">
            <p class="template__lede">
              Clean is simple and spacious. Business shows CGST and SGST in separate columns.
              Household puts the amount due and the UPI QR code first.
            </p>
            <div class="template__grid">
              <lpg-form-field
                label="Household customers"
                for="it-domestic"
                [control]="form.controls.domestic_layout"
              >
                <p-select
                  inputId="it-domestic"
                  formControlName="domestic_layout"
                  [options]="layouts"
                  [filter]="true"
                  [resetFilterOnHide]="true"
                  [fluid]="true"
                />
              </lpg-form-field>
              <lpg-form-field
                label="Business customers"
                for="it-business"
                [control]="form.controls.business_layout"
                hint="Commercial, industrial and government."
              >
                <p-select
                  inputId="it-business"
                  formControlName="business_layout"
                  [options]="layouts"
                  [filter]="true"
                  [resetFilterOnHide]="true"
                  [fluid]="true"
                />
              </lpg-form-field>
              <lpg-form-field
                label="Accent colour"
                for="it-accent"
                [control]="form.controls.accent_color"
                hint="A dark colour reads best on paper."
                [messages]="{ pattern: 'A colour is # and six hex digits, like #1f3a93.' }"
              >
                <div class="template__colour">
                  <input
                    type="color"
                    aria-label="Pick the accent colour"
                    [value]="form.controls.accent_color.value"
                    (input)="pickColour($event)"
                  />
                  <input pInputText id="it-accent" formControlName="accent_color" [fluid]="true" />
                </div>
              </lpg-form-field>
            </div>
          </lpg-section-card>

          <lpg-section-card heading="What to show">
            <div class="template__toggles">
              @for (toggle of toggles; track toggle.control) {
                <div class="template__toggle">
                  <label [for]="'it-' + toggle.control">{{ toggle.label }}</label>
                  <p-toggleswitch
                    [inputId]="'it-' + toggle.control"
                    [formControlName]="toggle.control"
                  />
                </div>
              }
            </div>
          </lpg-section-card>

          <div class="modal-actions">
            <button pButton type="submit" [disabled]="saving() || form.pristine">
              @if (saving()) {
                <i class="pi pi-spin pi-spinner"></i>
              }
              Save invoice template
            </button>
          </div>
        </form>

        <lpg-section-card heading="Logo and signature">
          <div class="template__grid">
            @for (image of images; track image.key) {
              <div class="template__image">
                <span class="template__image-label">{{ image.label }}</span>
                @if (imageUrls()[image.key]; as url) {
                  <img [src]="url" [alt]="image.label + ' on your invoices'" />
                  <button
                    pButton
                    type="button"
                    size="small"
                    severity="danger"
                    [outlined]="true"
                    [disabled]="removing() === image.key"
                    (click)="remove(image.key)"
                  >
                    Remove {{ image.label.toLowerCase() }}
                  </button>
                } @else {
                  <lpg-document-upload
                    accept="image/png,image/jpeg,image/webp"
                    hint="PNG, JPG or WebP · up to 2 MB"
                    [maxBytes]="maxImageBytes"
                    [inputId]="'it-' + image.key"
                    [uploader]="image.upload"
                  />
                }
              </div>
            }
          </div>
        </lpg-section-card>
      </div>

      <lpg-section-card heading="Preview" class="template__preview">
        <div class="template__preview-bar" role="group" aria-label="Sample customer">
          @for (kind of kinds; track kind.value) {
            <button
              pButton
              type="button"
              size="small"
              [outlined]="previewKind() !== kind.value"
              [attr.aria-pressed]="previewKind() === kind.value"
              (click)="preview(kind.value)"
            >
              {{ kind.label }}
            </button>
          }
          @if (previewHref(); as href) {
            <a class="template__open" [href]="href" target="_blank" rel="noopener">
              Open in new tab
            </a>
          }
          @if (previewing()) {
            <i class="pi pi-spin pi-spinner" aria-label="Preparing preview"></i>
          }
        </div>
        @if (previewUrl(); as url) {
          <iframe class="template__frame" [src]="url" title="Sample invoice preview"></iframe>
        }
      </lpg-section-card>
    </div>
  `,
  styles: [
    `
      .template {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(22rem, 1fr));
        align-items: start;
        gap: var(--spacing-lg);
        padding-block-end: var(--spacing-xl);
      }
      .template__settings {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-lg);
        min-inline-size: 0;
      }
      .template__lede {
        margin: 0 0 var(--spacing-md);
        color: var(--color-text-secondary);
        font-size: var(--typography-body-small-font-size);
      }
      .template__open {
        margin-inline-start: auto;
        color: var(--color-action-primary);
        font-size: var(--typography-body-small-font-size);
      }
      .template__grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr));
        gap: var(--spacing-md);
      }
      .template__colour {
        display: flex;
        align-items: center;
        gap: var(--spacing-sm);
      }
      .template__colour input[type='color'] {
        inline-size: var(--component-control-height);
        block-size: var(--component-control-height);
        padding: 0;
        border: 0;
        background: none;
        cursor: pointer;
      }
      .template__toggles {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-md);
      }
      .template__toggle {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--spacing-md);
      }
      .template__image {
        display: flex;
        flex-direction: column;
        align-items: flex-start;
        gap: var(--spacing-sm);
      }
      .template__image-label {
        font-size: var(--typography-body-small-font-size);
        color: var(--color-text-secondary);
      }
      .template__image img {
        max-inline-size: 12rem;
        max-block-size: 5rem;
      }
      .template__preview-bar {
        display: flex;
        align-items: center;
        gap: var(--spacing-sm);
        margin-block-end: var(--spacing-md);
      }
      .template__frame {
        inline-size: 100%;
        aspect-ratio: 210 / 297;
        border: 0;
      }
    `,
  ],
})
export class InvoiceTemplateSettings implements OnInit {
  private readonly service = inject(InvoiceTemplateService);
  private readonly messages = inject(MessageService);
  private readonly sanitizer = inject(DomSanitizer);
  private readonly destroyRef = inject(DestroyRef);
  private readonly fb = inject(FormBuilder);

  protected readonly maxImageBytes = MAX_IMAGE_BYTES;
  protected readonly layouts: { label: string; value: Layout }[] = [
    { label: 'Clean', value: 'clean' },
    { label: 'Business', value: 'business' },
    { label: 'Household', value: 'household' },
  ];
  protected readonly kinds: { label: string; value: CustomerKind }[] = [
    { label: 'Household sample', value: 'domestic' },
    { label: 'Business sample', value: 'business' },
  ];
  protected readonly toggles = [
    { control: 'show_bank_details', label: 'Bank account details' },
    { control: 'show_upi_qr', label: 'UPI payment QR code' },
    { control: 'show_hsn_summary', label: 'HSN tax summary' },
  ] as const;
  protected readonly images = (['logo', 'signature'] as const).map((key) => ({
    key,
    label: key === 'logo' ? 'Logo' : 'Signature',
    upload: (file: File) => this.upload(key, file),
  }));

  protected readonly saving = signal(false);
  protected readonly removing = signal<InvoiceImage | null>(null);
  protected readonly previewing = signal(false);
  protected readonly previewKind = signal<CustomerKind>('domestic');
  protected readonly previewUrl = signal<SafeResourceUrl | null>(null);
  protected readonly imageUrls = signal<Record<InvoiceImage, string | null>>({
    logo: null,
    signature: null,
  });
  protected readonly previewHref = signal<string | null>(null);

  readonly form = this.fb.nonNullable.group({
    domestic_layout: ['clean' as Layout],
    business_layout: ['clean' as Layout],
    accent_color: ['#1f3a93', [Validators.required, Validators.pattern(COLOUR_PATTERN)]],
    show_bank_details: [true],
    show_upi_qr: [true],
    show_hsn_summary: [true],
  });

  constructor() {
    this.destroyRef.onDestroy(() => this.releasePreview());
  }

  ngOnInit(): void {
    this.service.get().subscribe({
      next: (settings) => {
        this.fill(settings);
        this.preview(this.previewKind());
      },
      error: () => undefined,
    });
  }

  protected pickColour(event: Event): void {
    const control = this.form.controls.accent_color;
    control.setValue((event.target as HTMLInputElement).value);
    control.markAsDirty();
  }

  protected save(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    this.saving.set(true);
    this.service.save(this.form.getRawValue()).subscribe({
      next: (settings) => {
        this.saving.set(false);
        this.fill(settings);
        this.preview(this.previewKind());
        this.messages.add({
          severity: 'success',
          summary: 'Saved',
          detail: 'Invoices printed from now on use this template.',
        });
      },
      // Server validation messages are toasted globally.
      error: () => this.saving.set(false),
    });
  }

  /** Shows a sample with what is in the form now, saved or not. */
  protected preview(kind: CustomerKind): void {
    this.previewKind.set(kind);
    if (this.form.invalid) return;
    this.previewing.set(true);
    this.service
      .preview({ ...this.form.getRawValue(), customer_type: kind })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (pdf) => {
          this.previewing.set(false);
          this.releasePreview();
          const url = URL.createObjectURL(pdf);
          this.previewHref.set(url);
          this.previewUrl.set(safeFrameUrl(this.sanitizer, url));
        },
        error: () => this.previewing.set(false),
      });
  }

  protected remove(image: InvoiceImage): void {
    this.removing.set(image);
    this.service.remove(image).subscribe({
      next: (settings) => {
        this.removing.set(null);
        this.showImages(settings);
        this.preview(this.previewKind());
      },
      error: () => this.removing.set(null),
    });
  }

  private upload(image: InvoiceImage, file: File): Observable<{ blobRef: string }> {
    return this.service.upload(image, file).pipe(
      tap((settings) => {
        this.showImages(settings);
        this.preview(this.previewKind());
      }),
      map(() => ({ blobRef: image })),
    );
  }

  private showImages(settings: InvoiceTemplateResponse): void {
    this.imageUrls.set({
      logo: settings.logo_url ?? null,
      signature: settings.signature_url ?? null,
    });
  }

  private fill(settings: InvoiceTemplateResponse): void {
    this.showImages(settings);
    this.form.reset({
      domestic_layout: settings.domestic_layout ?? 'clean',
      business_layout: settings.business_layout ?? 'clean',
      accent_color: settings.accent_color ?? '#1f3a93',
      show_bank_details: settings.show_bank_details ?? true,
      show_upi_qr: settings.show_upi_qr ?? true,
      show_hsn_summary: settings.show_hsn_summary ?? true,
    });
  }

  private releasePreview(): void {
    const url = this.previewHref();
    if (url) URL.revokeObjectURL(url);
  }
}
