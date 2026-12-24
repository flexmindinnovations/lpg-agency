import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnInit,
  computed,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { ButtonDirective } from 'primeng/button';
import { InputText } from 'primeng/inputtext';
import { Select } from 'primeng/select';
import { Textarea } from 'primeng/textarea';
import {
  NotifyService,
  VendorService,
  errorMessageFor,
  type VendorResponse,
} from '@lpg/shared/data-access';
import {
  DetailItemComponent,
  DetailListComponent,
  FormFieldComponent,
  HeaderTitlePortalDirective,
  PageHeaderComponent,
  SectionCardComponent,
  StepFormComponent,
  validateForSubmit,
  type HasUnsavedChanges,
  type StepDefinition,
} from '@lpg/shared/ui';
import {
  GST_STATES,
  OMC_OPTIONS,
  buildVendorForm,
  flattenVendorForm,
  maskAccountNumber,
  nestVendorForm,
  omcLabel,
  toVendorForm,
  toVendorRequest,
} from './vendor-form';

const STEPS: readonly StepDefinition[] = [
  { title: 'Supplier', description: 'Who the cylinders are bought from.' },
  {
    title: 'Contact and address',
    description: 'How to reach them, and where. The state decides CGST and SGST or IGST on bills.',
  },
  {
    title: 'Tax and payment',
    description: 'Their tax numbers and bank details. All of these are optional.',
  },
  { title: 'Review', description: 'Check everything before saving.' },
];

/** The step groups of the form, by step number; the Review step has none. */
const STEP_GROUPS = ['supplier', 'contact', 'tax'] as const;

/**
 * Add or edit a vendor as a page of steps (feature 86), at `/vendors/new` and
 * `/vendors/:id/edit`. Only an admin (`tenant:configure`) reaches it; the list
 * page keeps the read-only view for everyone else.
 */
@Component({
  selector: 'lpg-vendor-form-page',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    ButtonDirective,
    InputText,
    Select,
    Textarea,
    FormFieldComponent,
    HeaderTitlePortalDirective,
    PageHeaderComponent,
    SectionCardComponent,
    DetailListComponent,
    DetailItemComponent,
    StepFormComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="page-header">
      <ng-template lpgHeaderTitlePortal>
        <lpg-page-header [title]="title()" [subtitle]="subtitle()" />
      </ng-template>
    </div>

    @if (loading()) {
      <p class="page-lede" role="status">Loading the vendor…</p>
    } @else if (loadError(); as message) {
      <div class="empty-state">
        <i class="pi pi-exclamation-circle empty-state__icon"></i>
        <p class="empty-state__title">This vendor could not be opened</p>
        <p class="empty-state__description">{{ message }}</p>
        <button pButton type="button" class="mt-4" (click)="leave()">
          <i class="pi pi-arrow-left"></i><span>Back to vendors</span>
        </button>
      </div>
    } @else {
      <lpg-step-form
        [steps]="steps"
        [(step)]="step"
        [beforeNext]="stepIsValid"
        [saving]="submitting()"
        [saveLabel]="editing() ? 'Save changes' : 'Add vendor'"
        (save)="save()"
        (cancelled)="leave()"
      >
        @switch (step()) {
          @case (1) {
            <div [formGroup]="form.controls.supplier" class="step-fields">
              <lpg-form-field
                label="Name"
                for="vendor-name"
                [control]="form.controls.supplier.controls.name"
                [messages]="{ required: 'Vendor name is required.' }"
              >
                <input
                  pInputText
                  id="vendor-name"
                  type="text"
                  formControlName="name"
                  placeholder="e.g. IOCL Taloja Bottling Plant"
                  [fluid]="true"
                />
              </lpg-form-field>
              <lpg-form-field
                label="OMC"
                for="vendor-omc"
                [control]="form.controls.supplier.controls.omc"
                [messages]="{ required: 'Choose the OMC.' }"
              >
                <p-select
                  [filter]="true"
                  [resetFilterOnHide]="true"
                  inputId="vendor-omc"
                  formControlName="omc"
                  [options]="omcOptions"
                  optionLabel="label"
                  optionValue="value"
                  appendTo="body"
                  [fluid]="true"
                />
              </lpg-form-field>
              <lpg-form-field label="Plant or depot code" for="vendor-plant-code">
                <input
                  pInputText
                  id="vendor-plant-code"
                  type="text"
                  formControlName="plantCode"
                  [fluid]="true"
                />
              </lpg-form-field>
            </div>
          }
          @case (2) {
            <div [formGroup]="form.controls.contact" class="step-fields">
              <div class="step-fields__row">
                <lpg-form-field label="Contact person" for="vendor-contact">
                  <input
                    pInputText
                    id="vendor-contact"
                    type="text"
                    formControlName="contactPerson"
                    [fluid]="true"
                  />
                </lpg-form-field>
                <lpg-form-field
                  label="Phone"
                  for="vendor-phone"
                  [control]="form.controls.contact.controls.phone"
                  [messages]="{
                    required: 'Phone number is required.',
                    pattern: 'Enter a valid phone number, for example 98765 43210.',
                  }"
                >
                  <input
                    pInputText
                    id="vendor-phone"
                    type="tel"
                    formControlName="phone"
                    placeholder="98765 43210"
                    [fluid]="true"
                  />
                </lpg-form-field>
              </div>
              <lpg-form-field
                label="Email"
                for="vendor-email"
                [control]="form.controls.contact.controls.email"
                [messages]="{ email: 'Enter a valid email address.' }"
              >
                <input
                  pInputText
                  id="vendor-email"
                  type="email"
                  formControlName="email"
                  [fluid]="true"
                />
              </lpg-form-field>
              <lpg-form-field label="Address" for="vendor-address">
                <input
                  pInputText
                  id="vendor-address"
                  type="text"
                  formControlName="addressLine"
                  [fluid]="true"
                />
              </lpg-form-field>
              <div class="step-fields__row">
                <lpg-form-field label="City" for="vendor-city">
                  <input
                    pInputText
                    id="vendor-city"
                    type="text"
                    formControlName="city"
                    [fluid]="true"
                  />
                </lpg-form-field>
                <lpg-form-field label="State" for="vendor-state">
                  <p-select
                    [filter]="true"
                    [resetFilterOnHide]="true"
                    [showClear]="true"
                    inputId="vendor-state"
                    formControlName="state"
                    [options]="states"
                    appendTo="body"
                    [fluid]="true"
                  />
                </lpg-form-field>
                <lpg-form-field
                  label="PIN code"
                  for="vendor-pincode"
                  [control]="form.controls.contact.controls.pincode"
                  [messages]="{ identifier: 'Enter a 6-digit PIN code.' }"
                >
                  <input
                    pInputText
                    id="vendor-pincode"
                    type="text"
                    inputmode="numeric"
                    formControlName="pincode"
                    [fluid]="true"
                  />
                </lpg-form-field>
              </div>
            </div>
          }
          @case (3) {
            <div [formGroup]="form.controls.tax" class="step-fields">
              <div class="step-fields__row">
                <lpg-form-field
                  label="GSTIN"
                  for="vendor-gstin"
                  [control]="form.controls.tax.controls.gstin"
                  [messages]="{ identifier: 'Enter a valid 15-character GSTIN.' }"
                >
                  <input
                    pInputText
                    id="vendor-gstin"
                    type="text"
                    formControlName="gstin"
                    placeholder="27AAPFU0939F1ZV"
                    [fluid]="true"
                  />
                </lpg-form-field>
                <lpg-form-field
                  label="PAN"
                  for="vendor-pan"
                  [control]="form.controls.tax.controls.pan"
                  [messages]="{ identifier: 'Enter a valid 10-character PAN.' }"
                >
                  <input
                    pInputText
                    id="vendor-pan"
                    type="text"
                    formControlName="pan"
                    placeholder="AAPFU0939F"
                    [fluid]="true"
                  />
                </lpg-form-field>
              </div>
              <lpg-form-field label="Payment terms" for="vendor-terms">
                <input
                  pInputText
                  id="vendor-terms"
                  type="text"
                  formControlName="paymentTerms"
                  placeholder="e.g. Advance, 7 days"
                  [fluid]="true"
                />
              </lpg-form-field>
              <div class="step-fields__row">
                <lpg-form-field label="Bank" for="vendor-bank">
                  <input
                    pInputText
                    id="vendor-bank"
                    type="text"
                    formControlName="bankName"
                    [fluid]="true"
                  />
                </lpg-form-field>
                <lpg-form-field
                  label="Account number"
                  for="vendor-account"
                  [control]="form.controls.tax.controls.bankAccountNumber"
                  [messages]="{ identifier: 'Enter the account number, 6 to 18 digits.' }"
                >
                  <input
                    pInputText
                    id="vendor-account"
                    type="text"
                    inputmode="numeric"
                    formControlName="bankAccountNumber"
                    [fluid]="true"
                  />
                </lpg-form-field>
                <lpg-form-field
                  label="IFSC"
                  for="vendor-ifsc"
                  [control]="form.controls.tax.controls.bankIfsc"
                  [messages]="{ identifier: 'Enter a valid IFSC, like HDFC0001234.' }"
                >
                  <input
                    pInputText
                    id="vendor-ifsc"
                    type="text"
                    formControlName="bankIfsc"
                    [fluid]="true"
                  />
                </lpg-form-field>
              </div>
              <lpg-form-field label="Notes" for="vendor-notes">
                <textarea
                  pTextarea
                  id="vendor-notes"
                  rows="3"
                  formControlName="notes"
                  [fluid]="true"
                ></textarea>
              </lpg-form-field>
            </div>
          }
          @default {
            <lpg-section-card heading="Supplier">
              <button headerActions pButton type="button" size="small" text (click)="editStep(1)">
                <i class="pi pi-pencil"></i><span>Edit</span>
              </button>
              <lpg-detail-list>
                <lpg-detail-item label="Name">{{ summary().name }}</lpg-detail-item>
                <lpg-detail-item label="OMC">{{ omcLabel(summary().omc) }}</lpg-detail-item>
                <lpg-detail-item label="Plant or depot code">{{
                  summary().plantCode || '—'
                }}</lpg-detail-item>
              </lpg-detail-list>
            </lpg-section-card>
            <lpg-section-card heading="Contact and address">
              <button headerActions pButton type="button" size="small" text (click)="editStep(2)">
                <i class="pi pi-pencil"></i><span>Edit</span>
              </button>
              <lpg-detail-list>
                <lpg-detail-item label="Contact person">{{
                  summary().contactPerson || '—'
                }}</lpg-detail-item>
                <lpg-detail-item label="Phone">{{ summary().phone }}</lpg-detail-item>
                <lpg-detail-item label="Email">{{ summary().email || '—' }}</lpg-detail-item>
                <lpg-detail-item label="Address">{{
                  summary().addressLine || '—'
                }}</lpg-detail-item>
                <lpg-detail-item label="City">{{ summary().city || '—' }}</lpg-detail-item>
                <lpg-detail-item label="State">{{ summary().state || '—' }}</lpg-detail-item>
                <lpg-detail-item label="PIN code">{{ summary().pincode || '—' }}</lpg-detail-item>
              </lpg-detail-list>
            </lpg-section-card>
            <lpg-section-card heading="Tax and payment">
              <button headerActions pButton type="button" size="small" text (click)="editStep(3)">
                <i class="pi pi-pencil"></i><span>Edit</span>
              </button>
              <lpg-detail-list>
                <lpg-detail-item label="GSTIN">{{ summary().gstin || '—' }}</lpg-detail-item>
                <lpg-detail-item label="PAN">{{ summary().pan || '—' }}</lpg-detail-item>
                <lpg-detail-item label="Payment terms">{{
                  summary().paymentTerms || '—'
                }}</lpg-detail-item>
                <lpg-detail-item label="Bank">{{ summary().bankName || '—' }}</lpg-detail-item>
                <lpg-detail-item label="Account number">{{
                  maskAccountNumber(summary().bankAccountNumber) || '—'
                }}</lpg-detail-item>
                <lpg-detail-item label="IFSC">{{ summary().bankIfsc || '—' }}</lpg-detail-item>
                <lpg-detail-item label="Notes">{{ summary().notes || '—' }}</lpg-detail-item>
              </lpg-detail-list>
            </lpg-section-card>
          }
        }
      </lpg-step-form>
    }
  `,
  styles: [
    `
      :host {
        display: block;
      }

      .step-fields {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-md);
      }

      /* Short fields share a row; each keeps a readable width and wraps on a phone. */
      .step-fields__row {
        display: flex;
        flex-wrap: wrap;
        gap: var(--spacing-md);
      }

      .step-fields__row > lpg-form-field {
        flex: 1 1 14rem;
        min-inline-size: 0;
      }
    `,
  ],
})
export class VendorFormPage implements OnInit, HasUnsavedChanges {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly vendorService = inject(VendorService);
  private readonly notify = inject(NotifyService);
  private readonly stepForm = viewChild(StepFormComponent);

  protected readonly steps = STEPS;
  protected readonly omcOptions = [...OMC_OPTIONS];
  protected readonly states = [...GST_STATES];
  protected readonly omcLabel = omcLabel;
  protected readonly maskAccountNumber = maskAccountNumber;

  protected readonly form = buildVendorForm(inject(NonNullableFormBuilder));
  protected readonly step = signal(1);
  protected readonly submitting = signal(false);
  protected readonly loading = signal(false);
  protected readonly loadError = signal<string | null>(null);
  private readonly vendor = signal<VendorResponse | null>(null);
  private readonly vendorId = this.route.snapshot.paramMap.get('id');

  protected readonly editing = computed(() => this.vendorId !== null);
  protected readonly title = computed(() => (this.editing() ? 'Edit vendor' : 'Add a vendor'));
  protected readonly subtitle = computed(() =>
    this.editing()
      ? (this.vendor()?.name ?? 'Change a cylinder supplier.')
      : 'Add a cylinder supplier in a few steps.',
  );

  /** The whole form as typed, for the Review step. */
  protected readonly summary = signal(flattenVendorForm(this.form.getRawValue()));

  /** Checks one step's fields (marking them touched) before the user leaves it. */
  protected readonly stepIsValid = (step: number): boolean => {
    const group = this.groupFor(step);
    return group ? validateForSubmit(group, this.host.nativeElement) : true;
  };

  constructor() {
    this.form.valueChanges.subscribe(() =>
      this.summary.set(flattenVendorForm(this.form.getRawValue())),
    );
  }

  ngOnInit(): void {
    if (this.vendorId === null) return;
    this.loading.set(true);
    this.vendorService.getVendor(this.vendorId).subscribe({
      next: (vendor) => {
        this.vendor.set(vendor);
        this.form.reset(nestVendorForm(toVendorForm(vendor)));
        this.loading.set(false);
      },
      error: (error: unknown) => {
        this.loadError.set(errorMessageFor(error));
        this.loading.set(false);
      },
    });
  }

  hasUnsavedChanges(): boolean {
    return this.form.dirty;
  }

  protected editStep(step: number): void {
    this.stepForm()?.goTo(step);
  }

  protected save(): void {
    if (this.submitting()) return;
    for (let step = 1; step <= STEP_GROUPS.length; step++) {
      if (!this.stepIsValid(step)) {
        this.editStep(step);
        return;
      }
    }

    const body = toVendorRequest(flattenVendorForm(this.form.getRawValue()));
    const request = this.vendorId
      ? this.vendorService.updateVendor(this.vendorId, body)
      : this.vendorService.createVendor(body);

    this.submitting.set(true);
    request.subscribe({
      next: (saved) => {
        this.submitting.set(false);
        this.notify.success(`Vendor "${saved.name}" ${this.editing() ? 'updated' : 'added'}.`);
        this.form.markAsPristine();
        void this.router.navigate(['/vendors']);
      },
      error: () => this.submitting.set(false),
    });
  }

  protected leave(): void {
    void this.router.navigate(['/vendors']);
  }

  private groupFor(step: number) {
    const key = STEP_GROUPS[step - 1];
    return key ? this.form.controls[key] : null;
  }
}
