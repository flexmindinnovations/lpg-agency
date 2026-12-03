import { HeaderTitlePortalDirective, PageActionsDirective } from '@lpg/shared/ui/app-shell';
import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import {
  FormsModule,
  NonNullableFormBuilder,
  ReactiveFormsModule,
  Validators,
} from '@angular/forms';
import { ButtonDirective } from 'primeng/button';
import { InputText } from 'primeng/inputtext';
import { Select } from 'primeng/select';
import { Checkbox } from 'primeng/checkbox';
import { Drawer } from 'primeng/drawer';
import { DrawerA11yDirective, SectionCardComponent } from '@lpg/shared/ui';
import { Dialog } from 'primeng/dialog';
import { ConfirmationService } from 'primeng/api';
import {
  AgencyService,
  LicenseService,
  NotifyService,
  type IssuedLicenseResponse,
  type LicenseResponse,
  type TenantResponse,
} from '@lpg/shared/data-access';
import {
  DetailItemComponent,
  DetailListComponent,
  FormFieldComponent,
  PageHeaderComponent,
  StatusChipCell,
  type ChipSeverity,
  formatTimestamp,
  toSentenceCase,
} from '@lpg/shared/ui';
import { DataGridComponent, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import { forkJoin } from 'rxjs';

const PLAN_TIERS = ['basic', 'standard', 'premium'] as const;
const APP_TYPES = ['customer_app', 'driver_app', 'admin_app'] as const;
const VALIDITY_OPTIONS = [
  { label: '1 year', value: 365 },
  { label: '2 years', value: 730 },
  { label: '3 years', value: 1095 },
] as const;

/**
 * Platform-side license management — `super_admin`,
 * `license:manage_platform`, live-checked. The whole route is already
 * gated by this permission, so no further inner RBAC check is needed.
 */
@Component({
  selector: 'lpg-license-issuance-page',
  standalone: true,
  imports: [
    SectionCardComponent,
    PageActionsDirective,
    HeaderTitlePortalDirective,
    ReactiveFormsModule,
    FormsModule,
    ButtonDirective,
    InputText,
    Select,
    Checkbox,
    Drawer,
    DrawerA11yDirective,
    Dialog,
    DataGridComponent,
    FormFieldComponent,
    DetailListComponent,
    DetailItemComponent,
    PageHeaderComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="admin-page">
      <div class="page-header">
        <ng-template lpgHeaderTitlePortal>
          <lpg-page-header title="License Issuance" subtitle="Issue and manage agency licences." />
        </ng-template>
      </div>

      @if (!loading() && licenses().length === 0) {
        <div class="empty-state">
          <i class="pi pi-key empty-state__icon"></i>
          <p class="empty-state__title">No licenses issued yet</p>
          <p class="empty-state__description">Issue the first license to get started.</p>
          <button pButton class="mt-4" (click)="openIssueDrawer()">
            <i class="pi pi-plus"></i><span>Issue License</span>
          </button>
        </div>
      } @else {
        <ng-template lpgPageActions>
          <button pButton (click)="openIssueDrawer()">
            <i class="pi pi-plus"></i><span>Issue License</span>
          </button>
        </ng-template>
        <section class="grid-section">
          <lpg-data-grid
            [rows]="licenses()"
            [columns]="columns"
            [loading]="loading()"
            ariaLabel="Licenses"
          />
        </section>
      }

      <!-- Issue License Drawer -->
      <p-drawer
        [(visible)]="issueDrawerVisible"
        position="right"
        [modal]="true"
        [closeOnEscape]="true"
        header="Issue a license"
        styleClass="w-full"
        [style]="{ width: '100%', maxWidth: 'var(--drawer-width)' }"
      >
        <ng-template #content>
          <form
            id="issueLicenseForm"
            [formGroup]="issueForm"
            (ngSubmit)="issue()"
            novalidate
            class="dialog-form"
          >
            <div class="dialog-form__fields">
              <lpg-form-field
                label="Agency"
                for="issue-tenant-id"
                [control]="issueForm.controls.tenantId"
                [messages]="{ required: 'Select an agency to issue a license for.' }"
              >
                <p-select
                  [filter]="true"
                  [resetFilterOnHide]="true"
                  inputId="issue-tenant-id"
                  formControlName="tenantId"
                  [options]="unlicensedAgencyOptions()"
                  optionLabel="label"
                  optionValue="value"
                  placeholder="Select an agency without a license"
                  emptyMessage="Every agency already has a license"
                  appendTo="body"
                  [fluid]="true"
                  (onChange)="onIssueTenantChange($event.value)"
                >
                </p-select>
              </lpg-form-field>

              @if (selectedIssueTenant(); as tenant) {
                <div class="tenant-preview">
                  <lpg-detail-item label="Agency code">{{ tenant.slug }}</lpg-detail-item>
                  <lpg-detail-item label="Plan">{{
                    planLabel(tenant.subscription_plan)
                  }}</lpg-detail-item>
                  <lpg-detail-item label="Primary contact">{{
                    tenant.primary_contact_email
                  }}</lpg-detail-item>
                  <lpg-detail-item label="Country">{{ tenant.country }}</lpg-detail-item>
                </div>
              }

              <lpg-form-field
                label="Plan tier"
                for="issue-plan-tier"
                [control]="issueForm.controls.planTier"
              >
                <p-select
                  [filter]="true"
                  [resetFilterOnHide]="true"
                  inputId="issue-plan-tier"
                  formControlName="planTier"
                  [options]="planTierOptions"
                  optionLabel="label"
                  optionValue="value"
                  appendTo="body"
                  [fluid]="true"
                >
                </p-select>
              </lpg-form-field>
              <lpg-form-field
                label="Validity"
                for="issue-validity-days"
                [control]="issueForm.controls.validityDays"
              >
                <p-select
                  [filter]="true"
                  [resetFilterOnHide]="true"
                  inputId="issue-validity-days"
                  formControlName="validityDays"
                  [options]="validityOptions"
                  optionLabel="label"
                  optionValue="value"
                  appendTo="body"
                  [fluid]="true"
                >
                </p-select>
              </lpg-form-field>
            </div>
            <div class="modal-actions">
              <button
                pButton
                type="button"
                severity="secondary"
                (click)="issueDrawerVisible.set(false)"
              >
                Cancel
              </button>
              <button pButton type="submit" [disabled]="submitting()">
                @if (submitting()) {
                  <i class="pi pi-spin pi-spinner"></i>
                }
                Issue license
              </button>
            </div>
          </form>
        </ng-template>
      </p-drawer>

      <!-- Shown-once plaintext key dialog -->
      <p-dialog
        [visible]="issuedKey() !== null"
        (visibleChange)="$event ? null : closeIssuedKeyDialog()"
        [modal]="true"
        [closable]="false"
        header="License issued"
        [style]="{ width: '32rem', maxWidth: '100%' }"
      >
        @if (issuedKey(); as issued) {
          <p class="page-lede">
            Copy this key now and share it with the agency — it will never be shown again.
          </p>
          <div class="issued-key">{{ issued.plaintext_key }}</div>

          @if (activatedLicense(); as activated) {
            <p class="activation-confirmed">
              <i class="pi pi-check-circle"></i>
              Activated — status: {{ statusLabel(activated.status) }}
            </p>
          }

          <div class="modal-actions">
            <button
              pButton
              type="button"
              severity="secondary"
              (click)="copyIssuedKey(issued.plaintext_key)"
            >
              <i class="pi pi-copy"></i>
              <span>Copy</span>
            </button>
            @if (!activatedLicense()) {
              <button
                pButton
                type="button"
                severity="success"
                [disabled]="activating()"
                (click)="activateIssuedLicense(issued)"
              >
                @if (activating()) {
                  <i class="pi pi-spin pi-spinner"></i>
                }
                Activate license
              </button>
            }
            <button pButton type="button" (click)="closeIssuedKeyDialog()">Done</button>
          </div>
        }
      </p-dialog>

      <!-- Flag Details Drawer -->
      <p-drawer
        header="License Details"
        [(visible)]="showDetailDrawer"
        (onHide)="closeDetails()"
        position="right"
        [modal]="true"
        styleClass="w-full"
        [style]="{ width: '100%', maxWidth: 'var(--drawer-width)' }"
      >
        <ng-template #content>
          @if (selectedLicense(); as license) {
            <div class="detail-view">
              <div class="detail-view__fields">
                <lpg-section-card heading="Details">
                  <lpg-detail-list>
                    <lpg-detail-item label="Agency">{{
                      license.tenant_name ?? '—'
                    }}</lpg-detail-item>
                    <lpg-detail-item label="Agency code">{{
                      agencyCodeFor(license.tenant_id)
                    }}</lpg-detail-item>
                    <lpg-detail-item label="Status">{{
                      statusLabel(license.status)
                    }}</lpg-detail-item>
                    <lpg-detail-item label="Plan">{{
                      planLabel(license.plan_tier)
                    }}</lpg-detail-item>
                    <lpg-detail-item label="Key">{{ license.key_prefix }}-****</lpg-detail-item>
                    <lpg-detail-item label="Issued">{{
                      formatDate(license.issued_at)
                    }}</lpg-detail-item>
                    <lpg-detail-item label="Expires">{{
                      formatDate(license.expires_at)
                    }}</lpg-detail-item>
                  </lpg-detail-list>
                </lpg-section-card>

                <lpg-section-card heading="Plan tier">
                  <form
                    [formGroup]="planTierForm"
                    (ngSubmit)="savePlanTier(license.tenant_id)"
                    class="dialog-form dialog-form--inline"
                  >
                    <div class="dialog-form__fields">
                      <lpg-form-field
                        label="Change plan tier"
                        for="detail-plan-tier"
                        [control]="planTierForm.controls.planTier"
                      >
                        <p-select
                          [filter]="true"
                          [resetFilterOnHide]="true"
                          inputId="detail-plan-tier"
                          formControlName="planTier"
                          [options]="planTierOptions"
                          optionLabel="label"
                          optionValue="value"
                          appendTo="body"
                          [fluid]="true"
                        >
                        </p-select>
                      </lpg-form-field>
                    </div>
                    <div class="modal-actions">
                      <button
                        pButton
                        type="submit"
                        severity="secondary"
                        [disabled]="savingPlanTier()"
                      >
                        @if (savingPlanTier()) {
                          <i class="pi pi-spin pi-spinner"></i>
                        }
                        Save plan tier
                      </button>
                    </div>
                  </form>
                </lpg-section-card>

                <lpg-section-card heading="Device limit">
                  <form
                    [formGroup]="deviceCapForm"
                    (ngSubmit)="saveDeviceCap(license.tenant_id)"
                    class="dialog-form dialog-form--inline"
                  >
                    <div class="dialog-form__fields">
                      <!-- Checkboxes, not p-multiselect: PrimeNG 22.0.0's option list reads a
                       template variable inside its @for track expression, so opening it
                       threw, showed no options and stopped other dropdowns opening. -->
                      <fieldset class="app-choices">
                        <legend class="app-choices__legend">Apps</legend>
                        @for (option of appTypeOptions; track option.value) {
                          <div class="app-choices__item">
                            <p-checkbox
                              [inputId]="'detail-app-' + option.value"
                              [binary]="true"
                              [ngModel]="
                                deviceCapForm.controls.appTypes.value.includes(option.value)
                              "
                              [ngModelOptions]="{ standalone: true }"
                              (onChange)="setAppSelected(option.value, $event.checked)"
                            />
                            <label [for]="'detail-app-' + option.value">{{ option.label }}</label>
                          </div>
                        }
                        <span class="app-choices__hint"
                          >Choose the apps this cap applies to. Limits are currently enforced for
                          the Driver and Admin apps, when device control is on.</span
                        >
                      </fieldset>
                      <lpg-form-field
                        label="Device cap"
                        for="detail-max-devices"
                        [control]="deviceCapForm.controls.maxDevices"
                        hint="Blank = unlimited."
                      >
                        <input
                          pInputText
                          id="detail-max-devices"
                          type="number"
                          min="0"
                          formControlName="maxDevices"
                          [fluid]="true"
                        />
                      </lpg-form-field>
                    </div>
                    <div class="modal-actions">
                      <button
                        pButton
                        type="submit"
                        severity="secondary"
                        [disabled]="
                          savingDeviceCap() || deviceCapForm.controls.appTypes.value.length === 0
                        "
                      >
                        @if (savingDeviceCap()) {
                          <i class="pi pi-spin pi-spinner"></i>
                        }
                        Save device cap
                      </button>
                    </div>
                  </form>
                </lpg-section-card>
              </div>

              @if (license.status === 'pending_activation') {
                <form
                  [formGroup]="activateForm"
                  (ngSubmit)="activateWithKey(license.tenant_id)"
                  class="dialog-form dialog-form--inline"
                  novalidate
                >
                  <div class="dialog-form__fields">
                    <lpg-form-field
                      label="Activate with key"
                      for="detail-activation-key"
                      hint="Paste the key that was shown when this license was issued."
                      [control]="activateForm.controls.key"
                      [messages]="{ required: 'Paste the license key.' }"
                    >
                      <input
                        pInputText
                        id="detail-activation-key"
                        formControlName="key"
                        autocomplete="off"
                        [fluid]="true"
                      />
                    </lpg-form-field>
                  </div>
                  <div class="modal-actions">
                    <button
                      pButton
                      type="button"
                      severity="secondary"
                      [disabled]="replacingKey()"
                      (click)="confirmReplaceKey(license)"
                    >
                      Generate new key
                    </button>
                    <button pButton type="submit" severity="success" [disabled]="activating()">
                      @if (activating()) {
                        <i class="pi pi-spin pi-spinner"></i>
                      }
                      Activate license
                    </button>
                  </div>
                </form>
              }

              <div class="modal-actions">
                <button pButton type="button" severity="secondary" (click)="closeDetails()">
                  Close
                </button>
                <button
                  pButton
                  type="button"
                  severity="danger"
                  [disabled]="license.status === 'revoked'"
                  (click)="confirmRevoke(license)"
                >
                  Revoke license
                </button>
              </div>
            </div>
          }
        </ng-template>
      </p-drawer>
    </div>
  `,
  styles: [
    `
      :host {
        display: block;
        block-size: 100%;
      }

      .admin-page {
        display: flex;
        flex-direction: column;
        block-size: 100%;
      }

      .issued-key {
        font-family: monospace;
        font-size: var(--typography-body-font-size);
        padding: var(--spacing-sm) var(--spacing-md);
        background: var(--color-surface-overlay);
        border-radius: var(--radius-sm);
        word-break: break-all;
        margin-block: var(--spacing-md);
      }

      .activation-confirmed {
        display: flex;
        align-items: center;
        gap: var(--spacing-xs);
        color: var(--color-feedback-success, #16a34a);
        font-size: var(--typography-body-small-font-size);
        margin-block-end: var(--spacing-md);
      }

      .tenant-preview {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-sm);
        padding: var(--spacing-md);
        background: var(--color-surface-overlay);
        border-radius: var(--radius-sm);
        margin-block-end: var(--spacing-md);
      }

      .app-choices {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-sm);
        margin: 0;
        padding: 0;
        border: none;
      }

      .app-choices__legend {
        padding: 0;
        margin-block-end: var(--spacing-sm);
        font-size: var(--typography-body-small-font-size);
        font-weight: var(--typography-label-font-weight);
        color: var(--color-text-primary);
      }

      .app-choices__item {
        display: flex;
        align-items: center;
        gap: var(--spacing-sm);
      }

      .app-choices__hint {
        font-size: var(--typography-caption-font-size);
        color: var(--color-text-secondary);
      }

      .detail-view__fields {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-lg);
      }
    `,
  ],
})
export class LicenseIssuancePage implements OnInit {
  private readonly formBuilder = inject(NonNullableFormBuilder);
  private readonly licenseService = inject(LicenseService);
  private readonly agencyService = inject(AgencyService);
  private readonly notify = inject(NotifyService);
  private readonly confirmation = inject(ConfirmationService);

  protected readonly loading = signal(false);
  protected readonly submitting = signal(false);
  protected readonly savingPlanTier = signal(false);
  protected readonly savingDeviceCap = signal(false);
  protected readonly activating = signal(false);
  protected readonly replacingKey = signal(false);
  protected readonly licenses = signal<LicenseResponse[]>([]);
  protected readonly agencies = signal<TenantResponse[]>([]);
  protected readonly issueDrawerVisible = signal(false);
  protected readonly issuedKey = signal<IssuedLicenseResponse | null>(null);
  protected readonly activatedLicense = signal<LicenseResponse | null>(null);
  protected readonly showDetailDrawer = signal(false);
  protected readonly selectedLicense = signal<LicenseResponse | null>(null);
  protected readonly selectedIssueTenant = signal<TenantResponse | null>(null);

  protected readonly planTierOptions = PLAN_TIERS.map((tier) => ({
    label: toSentenceCase(tier),
    value: tier,
  }));
  protected readonly appTypeOptions = APP_TYPES.map((appType) => ({
    label: toSentenceCase(appType),
    value: appType,
  }));
  protected readonly validityOptions = VALIDITY_OPTIONS.map((option) => ({ ...option }));

  /** Only agencies with no license at all can be issued one (DA-28) — an
   * agency that already has one is managed from its row instead. */
  protected readonly unlicensedAgencyOptions = () => {
    const licensed = new Set(this.licenses().map((license) => license.tenant_id));
    return this.agencies()
      .filter((agency) => !licensed.has(agency.id))
      .map((agency) => ({ label: `${agency.name} (${agency.slug})`, value: agency.id }));
  };

  protected readonly statusLabel = (status: string) => toSentenceCase(status);
  protected readonly planLabel = (plan: string) => toSentenceCase(plan);
  protected readonly formatDate = formatTimestamp;

  /** The code the agency's people sign in with (the tenant's slug). */
  protected readonly agencyCodeFor = (tenantId: string) =>
    this.agencies().find((agency) => agency.id === tenantId)?.slug ?? '—';

  /** `domain/license/license.py`'s `LicenseLifecycleState`:
   * pending_activation → active → grace → blocked/revoked. */
  private static readonly STATUS_SEVERITY: Record<string, ChipSeverity> = {
    pending_activation: 'warn',
    active: 'success',
    grace: 'warn',
    blocked: 'danger',
    revoked: 'danger',
  };

  /** Plan tier catalog: basic/standard/premium, read low-to-high as
   * neutral → better — same map used on the Agencies grid. */
  private static readonly PLAN_SEVERITY: Record<string, ChipSeverity> = {
    basic: 'secondary',
    standard: 'info',
    premium: 'success',
  };

  protected readonly columns: DataGridColumn<LicenseResponse>[] = [
    {
      field: 'tenant_name',
      header: 'Agency',
      sortable: true,
      filterable: true,
      valueFormatter: (value) => String(value ?? '—'),
      onLinkClick: (row) => this.openDetails(row),
    },
    {
      field: 'status',
      header: 'Status',
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: { severityMap: LicenseIssuancePage.STATUS_SEVERITY },
    },
    {
      field: 'plan_tier',
      header: 'Plan',
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: { severityMap: LicenseIssuancePage.PLAN_SEVERITY },
    },
    { field: 'key_prefix', header: 'Key' },
    { field: 'issued_at', header: 'Issued', sortable: true, valueFormatter: formatTimestamp },
    { field: 'expires_at', header: 'Expires', sortable: true, valueFormatter: formatTimestamp },
  ];

  protected readonly issueForm = this.formBuilder.group({
    tenantId: ['', [Validators.required]],
    planTier: ['standard', [Validators.required]],
    validityDays: [365, [Validators.required, Validators.min(1)]],
  });

  protected readonly planTierForm = this.formBuilder.group({
    planTier: ['standard', [Validators.required]],
  });

  protected readonly activateForm = this.formBuilder.group({
    key: ['', [Validators.required]],
  });

  protected readonly deviceCapForm = this.formBuilder.group({
    appTypes: this.formBuilder.control<string[]>([]),
    maxDevices: this.formBuilder.control<number | null>(null),
  });

  ngOnInit(): void {
    this.reload();
    this.agencyService.listAgencies().subscribe((agencies) => this.agencies.set(agencies));
  }

  private reload(): void {
    this.loading.set(true);
    this.licenseService.listLicenses().subscribe({
      next: (licenses) => {
        this.licenses.set(licenses);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }

  protected openIssueDrawer(): void {
    this.issueForm.reset({ planTier: 'standard', validityDays: 365 });
    this.selectedIssueTenant.set(null);
    this.issueDrawerVisible.set(true);
  }

  protected onIssueTenantChange(tenantId: string): void {
    this.selectedIssueTenant.set(this.agencies().find((agency) => agency.id === tenantId) ?? null);
  }

  protected issue(): void {
    if (this.submitting()) {
      return;
    }
    if (this.issueForm.invalid) {
      this.issueForm.markAllAsTouched();
      return;
    }

    this.submitting.set(true);
    const { tenantId, planTier, validityDays } = this.issueForm.getRawValue();

    this.licenseService.issueLicense(tenantId, planTier, validityDays).subscribe({
      next: (issued) => {
        this.submitting.set(false);
        this.issueDrawerVisible.set(false);
        this.activatedLicense.set(null);
        this.issuedKey.set(issued);
        this.reload();
      },
      error: () => this.submitting.set(false),
    });
  }

  protected copyIssuedKey(key: string): void {
    void navigator.clipboard.writeText(key);
    this.notify.success('Key copied to clipboard.', 'Copied');
  }

  protected activateIssuedLicense(issued: IssuedLicenseResponse): void {
    if (this.activating()) return;
    this.activating.set(true);

    this.licenseService.activateOnBehalfOf(issued.tenant_id, issued.plaintext_key).subscribe({
      next: (activated) => {
        this.activating.set(false);
        this.activatedLicense.set(activated);
        this.notify.success('License activated.');
        this.reload();
      },
      error: () => this.activating.set(false),
    });
  }

  /** Closing without activating is allowed (the agency can activate it
   * later, or the platform can from the license's row) — but the key is
   * never shown again, so ask first. */
  protected closeIssuedKeyDialog(): void {
    if (this.activatedLicense()) {
      this.dismissIssuedKey();
      return;
    }
    this.confirmation.confirm({
      header: 'Close without activating?',
      message:
        'This key will not be shown again. The license stays pending until someone activates it with this key — you can also generate a new key from the license later.',
      acceptLabel: 'Close',
      rejectLabel: 'Keep open',
      accept: () => this.dismissIssuedKey(),
    });
  }

  protected activateWithKey(tenantId: string): void {
    if (this.activating()) return;
    if (this.activateForm.invalid) {
      this.activateForm.markAllAsTouched();
      return;
    }
    this.activating.set(true);
    this.licenseService
      .activateOnBehalfOf(tenantId, this.activateForm.getRawValue().key.trim())
      .subscribe({
        next: () => {
          this.activating.set(false);
          this.notify.success('License activated.');
          this.reload();
          this.closeDetails();
        },
        error: () => this.activating.set(false),
      });
  }

  protected confirmReplaceKey(license: LicenseResponse): void {
    this.confirmation.confirm({
      header: 'Generate a new key?',
      message: `The current key for ${license.tenant_name ?? 'this agency'} will stop working.`,
      acceptLabel: 'Generate new key',
      rejectLabel: 'Cancel',
      accept: () => this.replaceKey(license.tenant_id),
    });
  }

  private replaceKey(tenantId: string): void {
    this.replacingKey.set(true);
    this.licenseService.replaceKey(tenantId).subscribe({
      next: (issued) => {
        this.replacingKey.set(false);
        this.closeDetails();
        this.activatedLicense.set(null);
        this.issuedKey.set(issued);
        this.reload();
      },
      error: () => this.replacingKey.set(false),
    });
  }

  protected dismissIssuedKey(): void {
    this.issuedKey.set(null);
    this.activatedLicense.set(null);
  }

  protected openDetails(license: LicenseResponse): void {
    this.selectedLicense.set(license);
    this.planTierForm.reset({ planTier: license.plan_tier });
    this.deviceCapForm.reset({ appTypes: [], maxDevices: null });
    this.activateForm.reset({ key: '' });
    this.showDetailDrawer.set(true);
  }

  protected closeDetails(): void {
    this.showDetailDrawer.set(false);
  }

  protected savePlanTier(tenantId: string): void {
    if (this.planTierForm.invalid) return;
    this.savingPlanTier.set(true);
    const { planTier } = this.planTierForm.getRawValue();

    this.licenseService.setPlanTier(tenantId, planTier).subscribe({
      next: () => {
        this.savingPlanTier.set(false);
        this.notify.success('Plan tier updated.');
        this.reload();
        this.closeDetails();
      },
      error: () => this.savingPlanTier.set(false),
    });
  }

  /** Keeps the selected apps in the order they are listed. */
  protected setAppSelected(appType: string, selected: boolean): void {
    const chosen = new Set(this.deviceCapForm.controls.appTypes.value);
    if (selected) {
      chosen.add(appType);
    } else {
      chosen.delete(appType);
    }
    this.deviceCapForm.controls.appTypes.setValue(APP_TYPES.filter((type) => chosen.has(type)));
  }

  protected saveDeviceCap(tenantId: string): void {
    if (this.deviceCapForm.invalid) return;
    const { appTypes, maxDevices } = this.deviceCapForm.getRawValue();
    if (appTypes.length === 0) return;

    this.savingDeviceCap.set(true);
    forkJoin(
      appTypes.map((appType) => this.licenseService.setDeviceCap(tenantId, appType, maxDevices)),
    ).subscribe({
      next: () => {
        this.savingDeviceCap.set(false);
        this.notify.success('Device cap updated.');
      },
      error: () => this.savingDeviceCap.set(false),
    });
  }

  protected confirmRevoke(license: LicenseResponse): void {
    this.confirmation.confirm({
      header: 'Revoke license?',
      message: `${license.tenant_name ?? 'This agency'} will lose access to the platform.`,
      acceptLabel: 'Revoke',
      rejectLabel: 'Cancel',
      acceptButtonStyleClass: 'p-button-danger',
      accept: () => this.revoke(license.tenant_id),
    });
  }

  private revoke(tenantId: string): void {
    this.licenseService.revokeLicense(tenantId).subscribe({
      next: () => {
        this.notify.success('License revoked.');
        this.reload();
        this.closeDetails();
      },
    });
  }
}
