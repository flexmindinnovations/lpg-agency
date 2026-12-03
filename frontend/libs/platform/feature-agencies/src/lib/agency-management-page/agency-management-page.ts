import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnInit,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ButtonDirective } from 'primeng/button';
import { InputText } from 'primeng/inputtext';
import { Drawer } from 'primeng/drawer';
import { DrawerA11yDirective, SectionCardComponent, DetailListComponent } from '@lpg/shared/ui';
import { AgencyModules } from '../agency-modules/agency-modules';
import {
  AgencyService,
  NotifyService,
  type AgencyUserSetupResponse,
  type CreateAgencyResponse,
  type StaffUserResponse,
} from '@lpg/shared/data-access';
import {
  DetailItemComponent,
  FormFieldComponent,
  PageHeaderComponent,
  StatusChipCell,
  type ChipSeverity,
  toSentenceCase,
} from '@lpg/shared/ui';
import { DataGridComponent, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import { HeaderTitlePortalDirective, PageActionsDirective } from '@lpg/shared/ui/app-shell';
import type { TenantResponse } from '@lpg/shared/data-access';

/** Mirrors `domain/tenant/tenant.py`'s `SLUG_PATTERN` and length bounds. The
 * agency code is also the future subdomain, so it is a lowercase DNS label. */
const SLUG_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const SLUG_MIN_LENGTH = 3;
const SLUG_MAX_LENGTH = 40;

/** "Orient LPG Agency" → "orient-lpg-agency": a starting suggestion for the
 * agency code, which the user can still edit. */
export function suggestAgencyCode(name: string): string {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, SLUG_MAX_LENGTH)
    .replace(/-+$/g, '');
}

/** What the one-time setup-link drawer shows, whichever action produced it. */
interface SetupLinkView {
  heading: string;
  agency: string;
  email: string;
  path: string;
  expiresAt: string;
}

/**
 * Platform Console landing page — lists every agency (tenant) with its
 * lifecycle status, plus a detail drawer for Suspend/Reactivate/Close and a
 * Create-agency drawer (agency + its first admin, one-time setup link).
 * `super_admin`, `tenant:manage_platform`, live-checked. Metadata only —
 * never tenant business data (`domain/tenant/tenant.py`'s status
 * transitions: `trial` → `active` → `suspended` ⇄ `active`, `close()`
 * terminal from any of the three).
 */
@Component({
  selector: 'lpg-agency-management-page',
  standalone: true,
  imports: [
    DetailListComponent,
    SectionCardComponent,
    PageActionsDirective,
    AgencyModules,
    HeaderTitlePortalDirective,
    ButtonDirective,
    Drawer,
    DrawerA11yDirective,
    DataGridComponent,
    ReactiveFormsModule,
    InputText,
    DetailItemComponent,
    FormFieldComponent,
    PageHeaderComponent,
    RouterLink,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '(document:keydown.escape)': 'closeDetailsOnEscape()' },
  template: `
    <div class="admin-page">
      <div class="page-header">
        <ng-template lpgHeaderTitlePortal>
          <lpg-page-header title="Agencies" subtitle="Every agency on the platform." />
        </ng-template>
      </div>

      <ng-template lpgPageActions>
        <button pButton type="button" (click)="openCreateDrawer()">
          <i class="pi pi-plus"></i><span>Create agency</span>
        </button>
      </ng-template>

      @if (!loading() && agencies().length === 0) {
        <div class="empty-state">
          <i class="pi pi-building empty-state__icon"></i>
          <p class="empty-state__title">No agencies yet</p>
        </div>
      } @else {
        <section class="grid-section">
          <lpg-data-grid
            [rows]="agencies()"
            [columns]="columns"
            [loading]="loading()"
            ariaLabel="Agencies"
          />
        </section>
      }

      <!-- Create agency -->
      <p-drawer
        header="Create an agency"
        [(visible)]="createDrawerVisible"
        position="right"
        [modal]="true"
        [closeOnEscape]="true"
        styleClass="w-full"
        [style]="{ width: '100%', maxWidth: 'var(--drawer-width)' }"
      >
        <ng-template #content>
          <form
            id="createAgencyForm"
            [formGroup]="form"
            (ngSubmit)="submit()"
            novalidate
            class="dialog-form"
          >
            <div class="dialog-form__fields">
              <lpg-form-field
                label="Agency name"
                for="agency-name"
                [control]="form.controls.name"
                [messages]="{
                  required: 'Agency name is required.',
                  maxlength: 'Use at most 120 characters.',
                }"
              >
                <input
                  pInputText
                  id="agency-name"
                  type="text"
                  formControlName="name"
                  [fluid]="true"
                />
              </lpg-form-field>
              <lpg-form-field
                label="Agency code"
                for="agency-slug"
                [control]="form.controls.slug"
                [messages]="{
                  required: 'Agency code is required.',
                  minlength: 'Use at least 3 characters.',
                  maxlength: 'Use at most 40 characters.',
                  pattern:
                    'Lowercase letters, digits and single hyphens only, not starting or ending with a hyphen.',
                }"
              >
                <input
                  pInputText
                  id="agency-slug"
                  type="text"
                  formControlName="slug"
                  autocapitalize="off"
                  autocomplete="off"
                  spellcheck="false"
                  [fluid]="true"
                />
              </lpg-form-field>
              <lpg-form-field
                label="Primary contact email"
                for="agency-contact-email"
                [control]="form.controls.primaryContactEmail"
                [messages]="{
                  required: 'Contact email is required.',
                  email: 'Enter a valid email address.',
                }"
              >
                <input
                  pInputText
                  id="agency-contact-email"
                  type="email"
                  formControlName="primaryContactEmail"
                  [fluid]="true"
                />
              </lpg-form-field>
              <lpg-form-field
                label="First admin email"
                for="agency-admin-email"
                [control]="form.controls.adminEmail"
                [messages]="{
                  required: 'Admin email is required.',
                  email: 'Enter a valid email address.',
                }"
              >
                <input
                  pInputText
                  id="agency-admin-email"
                  type="email"
                  formControlName="adminEmail"
                  [fluid]="true"
                />
              </lpg-form-field>
            </div>

            <div class="modal-actions">
              <button
                pButton
                type="button"
                severity="secondary"
                (click)="createDrawerVisible.set(false)"
              >
                Cancel
              </button>
              <button pButton type="submit" [disabled]="submitting()">
                @if (submitting()) {
                  <i class="pi pi-spin pi-spinner"></i>
                }
                Create agency
              </button>
            </div>
          </form>
        </ng-template>
      </p-drawer>

      <!-- One-time setup link (Create agency, Add admin, New setup link) -->
      <p-drawer
        [header]="setupLink()?.heading ?? 'Setup link'"
        [(visible)]="setupLinkDrawerVisible"
        (onHide)="dismissSetupLink()"
        position="right"
        [modal]="true"
        [closeOnEscape]="true"
        styleClass="w-full"
        [style]="{ width: '100%', maxWidth: 'var(--drawer-width)' }"
      >
        <ng-template #content>
          @if (setupLink(); as result) {
            <div class="detail-view">
              <div class="detail-view__fields">
                <div class="detail-item">
                  <span class="detail-label">Agency</span>
                  <span class="detail-value">{{ result.agency }}</span>
                </div>
                <div class="detail-item">
                  <span class="detail-label">Admin</span>
                  <span class="detail-value">{{ result.email }}</span>
                </div>
                <lpg-form-field label="One-time password setup link" for="agency-setup-link">
                  <input
                    pInputText
                    #setupLinkField
                    id="agency-setup-link"
                    type="text"
                    readonly
                    [value]="setupUrl()"
                    (focus)="setupLinkField.select()"
                    [fluid]="true"
                  />
                </lpg-form-field>
                <p class="detail-note">
                  Send this link to the admin. It is shown only once, works once, and expires
                  {{ expiryLabel() }}. Email delivery is not configured, so nothing was sent.
                </p>
                <p class="detail-note">
                  The admin cannot sign in until the agency has an active license —
                  <a routerLink="/platform/licenses">issue one next</a>.
                </p>
              </div>

              <div class="modal-actions">
                <button pButton type="button" severity="secondary" (click)="dismissSetupLink()">
                  Done
                </button>
                <button pButton type="button" (click)="copySetupLink()">
                  <i class="pi pi-copy"></i><span>Copy link</span>
                </button>
              </div>
            </div>
          }
        </ng-template>
      </p-drawer>

      <p-drawer
        header="Agency Details"
        [(visible)]="showDetailDrawer"
        [closeOnEscape]="false"
        (onHide)="closeDetails()"
        position="right"
        [modal]="true"
        styleClass="w-full"
        [style]="{ width: '100%', maxWidth: 'var(--drawer-width)' }"
      >
        <ng-template #content>
          @if (selectedAgency(); as agency) {
            <div class="detail-view">
              <div class="detail-view__fields">
                <lpg-section-card heading="Details" [hasHeaderActions]="true">
                  @if (agency.status !== 'closed' && !editing()) {
                    <button
                      headerActions
                      pButton
                      type="button"
                      size="small"
                      severity="secondary"
                      class="details__edit"
                      (click)="startEdit(agency)"
                    >
                      <i class="pi pi-pencil"></i><span>Edit details</span>
                    </button>
                  }

                  @if (editing()) {
                    <form
                      [formGroup]="editForm"
                      (ngSubmit)="saveDetails(agency)"
                      novalidate
                      class="section-form"
                    >
                      <lpg-form-field
                        label="Agency name"
                        for="agency-edit-name"
                        [control]="editForm.controls.name"
                        [messages]="{
                          required: 'Agency name is required.',
                          pattern: 'Agency name is required.',
                          maxlength: 'Use at most 120 characters.',
                        }"
                      >
                        <input
                          pInputText
                          id="agency-edit-name"
                          type="text"
                          formControlName="name"
                          [fluid]="true"
                        />
                      </lpg-form-field>
                      <lpg-form-field
                        label="Primary contact email"
                        for="agency-edit-contact"
                        [control]="editForm.controls.primaryContactEmail"
                        [messages]="{
                          required: 'Contact email is required.',
                          email: 'Enter a valid email address.',
                        }"
                      >
                        <input
                          pInputText
                          id="agency-edit-contact"
                          type="email"
                          formControlName="primaryContactEmail"
                          [fluid]="true"
                        />
                      </lpg-form-field>
                      <p class="detail-hint">
                        The agency code can't be changed, because people use it to sign in to the
                        mobile apps. The plan comes from the license.
                      </p>
                      <div class="section-actions">
                        <button
                          pButton
                          type="button"
                          severity="secondary"
                          [disabled]="saving()"
                          (click)="editing.set(false)"
                        >
                          Cancel
                        </button>
                        <button pButton type="submit" [disabled]="saving()">
                          @if (saving()) {
                            <i class="pi pi-spin pi-spinner"></i>
                          }
                          Save changes
                        </button>
                      </div>
                    </form>
                  } @else {
                    <lpg-detail-list>
                      <div class="detail-item">
                        <span class="detail-label">Name</span>
                        <span class="detail-value">{{ agency.name }}</span>
                      </div>
                      <lpg-detail-item
                        label="Agency code"
                        info="Used to sign in to the mobile apps."
                      >
                        {{ agency.slug }}
                      </lpg-detail-item>
                      <div class="detail-item">
                        <span class="detail-label">Status</span>
                        <span class="detail-value">{{ statusLabel(agency.status) }}</span>
                      </div>
                      <div class="detail-item">
                        <span class="detail-label">Plan</span>
                        <span class="detail-value">{{ planLabel(agency.subscription_plan) }}</span>
                      </div>
                      <div class="detail-item">
                        <span class="detail-label">Primary contact</span>
                        <span class="detail-value">{{ agency.primary_contact_email }}</span>
                      </div>
                      <div class="detail-item">
                        <span class="detail-label">Country</span>
                        <span class="detail-value">{{ agency.country }}</span>
                      </div>
                    </lpg-detail-list>
                  }
                </lpg-section-card>
                <!-- Modules and users share the details' one scrolling area, so
                   neither can squeeze the details out of view. -->
                <lpg-agency-modules
                  [tenantId]="agency.id"
                  [agencyName]="agency.name"
                  [readonly]="agency.status === 'closed'"
                />

                <lpg-section-card heading="Users" [hasHeaderActions]="true">
                  @if (agency.status !== 'closed') {
                    <button
                      headerActions
                      pButton
                      type="button"
                      size="small"
                      severity="secondary"
                      (click)="toggleAddAdmin()"
                    >
                      <i class="pi pi-user-plus"></i><span>Add admin</span>
                    </button>
                  }

                  @if (addAdminOpen()) {
                    <form
                      [formGroup]="adminForm"
                      (ngSubmit)="addAdmin(agency)"
                      novalidate
                      class="section-form"
                    >
                      <lpg-form-field
                        label="New admin email"
                        for="agency-new-admin-email"
                        [control]="adminForm.controls.email"
                        [messages]="{
                          required: 'Email is required.',
                          email: 'Enter a valid email address.',
                        }"
                      >
                        <input
                          pInputText
                          id="agency-new-admin-email"
                          type="email"
                          formControlName="email"
                          [fluid]="true"
                        />
                      </lpg-form-field>
                      <div class="section-actions">
                        <button
                          pButton
                          type="button"
                          severity="secondary"
                          (click)="addAdminOpen.set(false)"
                        >
                          Cancel
                        </button>
                        <button pButton type="submit" [disabled]="acting()">
                          @if (acting()) {
                            <i class="pi pi-spin pi-spinner"></i>
                          }
                          Add admin
                        </button>
                      </div>
                    </form>
                  }

                  @if (usersLoading()) {
                    <p class="detail-hint">Loading users…</p>
                  } @else if (users().length === 0) {
                    <p class="detail-hint">No users yet.</p>
                  } @else {
                    <ul class="users__list">
                      @for (user of users(); track user.id) {
                        <li class="users__item">
                          <div class="users__who">
                            <span class="detail-value">{{ user.email }}</span>
                            <span class="detail-hint"
                              >{{ roleLabel(user.role)
                              }}{{ user.is_active ? '' : ' · inactive' }}</span
                            >
                          </div>
                          @if (
                            user.role === 'agency_admin' &&
                            user.is_active &&
                            agency.status !== 'closed'
                          ) {
                            <button
                              pButton
                              type="button"
                              size="small"
                              severity="secondary"
                              [disabled]="acting()"
                              (click)="issueSetupLink(agency, user)"
                            >
                              New setup link
                            </button>
                          }
                        </li>
                      }
                    </ul>
                  }
                </lpg-section-card>
              </div>

              <div class="modal-actions">
                <button pButton type="button" severity="secondary" (click)="closeDetails()">
                  Close panel
                </button>
                @if (agency.status === 'active') {
                  <button
                    pButton
                    type="button"
                    severity="warn"
                    [disabled]="acting()"
                    (click)="suspend(agency.id)"
                  >
                    @if (acting()) {
                      <i class="pi pi-spin pi-spinner"></i>
                    }
                    Suspend
                  </button>
                }
                @if (agency.status === 'suspended') {
                  <button
                    pButton
                    type="button"
                    severity="success"
                    [disabled]="acting()"
                    (click)="reactivate(agency.id)"
                  >
                    @if (acting()) {
                      <i class="pi pi-spin pi-spinner"></i>
                    }
                    Reactivate
                  </button>
                }
                @if (agency.status !== 'closed') {
                  <button
                    pButton
                    type="button"
                    severity="danger"
                    [disabled]="acting()"
                    (click)="closeAgency(agency.id)"
                  >
                    @if (acting()) {
                      <i class="pi pi-spin pi-spinner"></i>
                    }
                    Close agency
                  </button>
                }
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

      .users__item {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--spacing-sm);
        flex-wrap: wrap;
      }

      .users__list {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-sm);
        margin: 0;
        padding: 0;
        list-style: none;
      }

      .users__who {
        display: flex;
        flex-direction: column;
        min-inline-size: 0;
        overflow-wrap: anywhere;
      }

      .section-form {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-sm);
      }

      .section-actions {
        display: flex;
        flex-wrap: wrap;
        justify-content: flex-end;
        gap: var(--spacing-sm);
      }

      .detail-note {
        margin: 0;
        font-size: var(--typography-body-small-font-size);
        color: var(--color-text-primary);
      }

      .detail-hint {
        margin: 0;
        font-size: var(--typography-caption-font-size);
        color: var(--color-text-secondary);
      }

      .modal-actions {
        display: flex;
        flex-wrap: wrap;
        gap: var(--spacing-sm);
      }
    `,
  ],
})
export class AgencyManagementPage implements OnInit {
  private readonly agencyService = inject(AgencyService);
  private readonly notify = inject(NotifyService);
  private readonly formBuilder = inject(NonNullableFormBuilder);

  protected readonly setupLinkInput = viewChild<ElementRef<HTMLInputElement>>('setupLinkField');

  protected readonly form = this.formBuilder.group({
    name: ['', [Validators.required, Validators.maxLength(120)]],
    slug: [
      '',
      [
        Validators.required,
        Validators.minLength(SLUG_MIN_LENGTH),
        Validators.maxLength(SLUG_MAX_LENGTH),
        Validators.pattern(SLUG_PATTERN),
      ],
    ],
    primaryContactEmail: ['', [Validators.required, Validators.email]],
    adminEmail: ['', [Validators.required, Validators.email]],
  });

  protected readonly adminForm = this.formBuilder.group({
    email: ['', [Validators.required, Validators.email]],
  });

  protected readonly editForm = this.formBuilder.group({
    name: ['', [Validators.required, Validators.pattern(/\S/), Validators.maxLength(120)]],
    primaryContactEmail: ['', [Validators.required, Validators.email]],
  });

  protected readonly editing = signal(false);
  protected readonly saving = signal(false);

  protected readonly createDrawerVisible = signal(false);
  protected readonly setupLinkDrawerVisible = signal(false);
  protected readonly submitting = signal(false);
  protected readonly setupLink = signal<SetupLinkView | null>(null);

  protected readonly users = signal<StaffUserResponse[]>([]);
  protected readonly usersLoading = signal(false);
  protected readonly addAdminOpen = signal(false);

  protected readonly loading = signal(false);
  protected readonly acting = signal(false);
  protected readonly agencies = signal<TenantResponse[]>([]);
  protected readonly showDetailDrawer = signal(false);
  protected readonly selectedAgency = signal<TenantResponse | null>(null);

  protected readonly statusLabel = (status: string) => toSentenceCase(status);
  protected readonly roleLabel = (role: string) => toSentenceCase(role);
  protected readonly planLabel = (plan: string) => toSentenceCase(plan);

  /** `domain/tenant/tenant.py`'s lifecycle: `trial` → `active` →
   * `suspended` ⇄ `active`, `close()` terminal from any of the three. */
  private static readonly STATUS_SEVERITY: Record<string, ChipSeverity> = {
    trial: 'info',
    active: 'success',
    suspended: 'danger',
    closed: 'secondary',
  };

  /** Plan tier catalog (`application/license/entitlement.py`):
   * basic/standard/premium, read low-to-high as neutral → better. */
  private static readonly PLAN_SEVERITY: Record<string, ChipSeverity> = {
    basic: 'secondary',
    standard: 'info',
    premium: 'success',
  };

  protected readonly columns: DataGridColumn<TenantResponse>[] = [
    {
      field: 'name',
      header: 'Name',
      sortable: true,
      filterable: true,
      onLinkClick: (row) => this.openDetails(row),
    },
    { field: 'slug', header: 'Agency code', sortable: true },
    {
      field: 'status',
      header: 'Status',
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: { severityMap: AgencyManagementPage.STATUS_SEVERITY },
    },
    {
      field: 'subscription_plan',
      header: 'Plan',
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: { severityMap: AgencyManagementPage.PLAN_SEVERITY },
    },
  ];

  ngOnInit(): void {
    this.reload();

    // Suggest an agency code from the name until the user edits the code themselves.
    this.form.controls.name.valueChanges.subscribe((name) => {
      if (this.form.controls.slug.pristine) {
        this.form.controls.slug.setValue(suggestAgencyCode(name), { emitEvent: false });
      }
    });
  }

  private reload(): void {
    this.loading.set(true);
    this.agencyService.listAgencies().subscribe({
      next: (agencies) => {
        this.agencies.set(agencies);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }

  protected setupUrl(): string {
    const result = this.setupLink();
    return result ? `${globalThis.location.origin}${result.path}` : '';
  }

  protected expiryLabel(): string {
    const result = this.setupLink();
    return result ? `on ${new Date(result.expiresAt).toLocaleString()}` : '';
  }

  private showSetupLink(view: SetupLinkView): void {
    this.setupLink.set(view);
    this.setupLinkDrawerVisible.set(true);
  }

  protected openCreateDrawer(): void {
    this.form.reset();
    this.createDrawerVisible.set(true);
  }

  protected submit(): void {
    if (this.submitting()) {
      return;
    }
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }

    this.submitting.set(true);
    const { name, slug, primaryContactEmail, adminEmail } = this.form.getRawValue();

    this.agencyService
      .create({
        name: name.trim(),
        slug,
        primary_contact_email: primaryContactEmail.trim(),
        admin_email: adminEmail.trim(),
      })
      .subscribe({
        next: (response) => {
          this.submitting.set(false);
          this.createDrawerVisible.set(false);
          this.showCreatedLink(response);
          this.notify.success(`Agency "${response.tenant.name}" created.`);
          this.reload();
        },
        error: () => this.submitting.set(false),
      });
  }

  protected async copySetupLink(): Promise<void> {
    try {
      // The Clipboard API only exists on secure origins (HTTPS/localhost).
      await navigator.clipboard.writeText(this.setupUrl());
      this.notify.success('Setup link copied.');
    } catch {
      this.setupLinkInput()?.nativeElement.select();
      this.notify.info('Press Ctrl+C to copy the selected link.');
    }
  }

  protected dismissSetupLink(): void {
    this.setupLinkDrawerVisible.set(false);
    this.setupLink.set(null);
  }

  private showCreatedLink(response: CreateAgencyResponse): void {
    this.showSetupLink({
      heading: 'Agency created',
      agency: `${response.tenant.name} (${response.tenant.slug})`,
      email: response.admin_email,
      path: response.setup_path,
      expiresAt: response.setup_token_expires_at,
    });
  }

  private showIssuedLink(heading: string, agency: TenantResponse, issued: AgencyUserSetupResponse) {
    this.showSetupLink({
      heading,
      agency: `${agency.name} (${agency.slug})`,
      email: issued.email ?? '',
      path: issued.setup_path,
      expiresAt: issued.setup_token_expires_at,
    });
  }

  protected openDetails(agency: TenantResponse): void {
    this.selectedAgency.set(agency);
    this.addAdminOpen.set(false);
    this.adminForm.reset();
    this.editing.set(false);
    this.showDetailDrawer.set(true);
    this.loadUsers(agency.id);
  }

  protected startEdit(agency: TenantResponse): void {
    this.editForm.reset({
      name: agency.name,
      primaryContactEmail: agency.primary_contact_email,
    });
    this.editing.set(true);
  }

  protected saveDetails(agency: TenantResponse): void {
    if (this.saving()) {
      return;
    }
    if (this.editForm.invalid) {
      this.editForm.markAllAsTouched();
      return;
    }

    this.saving.set(true);
    const { name, primaryContactEmail } = this.editForm.getRawValue();
    this.agencyService
      .update(agency.id, {
        name: name.trim(),
        primary_contact_email: primaryContactEmail.trim(),
      })
      .subscribe({
        next: (updated) => {
          this.saving.set(false);
          this.agencies.update((agencies) =>
            agencies.map((item) => (item.id === updated.id ? updated : item)),
          );
          if (this.selectedAgency()?.id === updated.id) {
            this.selectedAgency.set(updated);
            this.editing.set(false);
          }
          this.notify.success('Agency details saved.');
        },
        error: () => this.saving.set(false),
      });
  }

  private loadUsers(tenantId: string): void {
    this.users.set([]);
    this.usersLoading.set(true);
    this.agencyService.listUsers(tenantId).subscribe({
      next: (users) => {
        this.users.set(users);
        this.usersLoading.set(false);
      },
      error: () => this.usersLoading.set(false),
    });
  }

  protected toggleAddAdmin(): void {
    this.adminForm.reset();
    this.addAdminOpen.update((open) => !open);
  }

  protected addAdmin(agency: TenantResponse): void {
    if (this.acting()) {
      return;
    }
    if (this.adminForm.invalid) {
      this.adminForm.markAllAsTouched();
      return;
    }

    this.acting.set(true);
    this.agencyService.addAdmin(agency.id, this.adminForm.getRawValue().email.trim()).subscribe({
      next: (issued) => {
        this.acting.set(false);
        this.addAdminOpen.set(false);
        this.adminForm.reset();
        this.notify.success('Admin added.');
        this.loadUsers(agency.id);
        this.showIssuedLink('Admin added', agency, issued);
      },
      error: () => this.acting.set(false),
    });
  }

  protected issueSetupLink(agency: TenantResponse, user: StaffUserResponse): void {
    if (this.acting()) {
      return;
    }
    this.acting.set(true);
    this.agencyService.issueSetupLink(agency.id, user.id).subscribe({
      next: (issued) => {
        this.acting.set(false);
        this.notify.success('New setup link created. Any older link no longer works.');
        this.showIssuedLink('New setup link', agency, issued);
      },
      error: () => this.acting.set(false),
    });
  }

  protected closeDetails(): void {
    this.showDetailDrawer.set(false);
  }

  /**
   * The details drawer does not use PrimeNG's own Escape handling, which would
   * close it together with the modules dialog above it. While a dialog is open,
   * Escape belongs to that dialog.
   */
  protected closeDetailsOnEscape(): void {
    if (!document.querySelector('.p-dialog')) {
      this.closeDetails();
    }
  }

  protected suspend(tenantId: string): void {
    this.acting.set(true);
    this.agencyService.suspend(tenantId).subscribe({
      next: () => {
        this.acting.set(false);
        this.notify.success('Agency suspended.');
        this.reload();
        this.closeDetails();
      },
      error: () => this.acting.set(false),
    });
  }

  protected reactivate(tenantId: string): void {
    this.acting.set(true);
    this.agencyService.reactivate(tenantId).subscribe({
      next: () => {
        this.acting.set(false);
        this.notify.success('Agency reactivated.');
        this.reload();
        this.closeDetails();
      },
      error: () => this.acting.set(false),
    });
  }

  protected closeAgency(tenantId: string): void {
    this.acting.set(true);
    this.agencyService.close(tenantId).subscribe({
      next: () => {
        this.acting.set(false);
        this.notify.success('Agency closed.');
        this.reload();
        this.closeDetails();
      },
      error: () => this.acting.set(false),
    });
  }
}
