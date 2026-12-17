import { HeaderTitlePortalDirective, PageActionsDirective } from '@lpg/shared/ui/app-shell';
import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { forkJoin, of, type Observable } from 'rxjs';
import { ButtonDirective } from 'primeng/button';
import { InputText } from 'primeng/inputtext';
import { Drawer } from 'primeng/drawer';
import { DrawerA11yDirective, SectionCardComponent } from '@lpg/shared/ui';
import { Select } from 'primeng/select';
import { DatePicker } from 'primeng/datepicker';
import {
  AdminFeatureFlagService,
  NotifyService,
  type FeatureFlagResponse,
} from '@lpg/shared/data-access';
import {
  DetailItemComponent,
  DetailListComponent,
  FormFieldComponent,
  PageHeaderComponent,
  StatusChipCell,
  formatTimestamp,
} from '@lpg/shared/ui';
import { DataGridComponent, type DataGridColumn } from '@lpg/shared/ui/data-grid';

/** `dd-mm-yyyy`-picker value → ISO date string, or `null` for an empty/
 * cleared field. */
function formatDateForApi(value: unknown): string | null {
  if (!value) return null;
  const dateObj = new Date(value as string | number | Date);
  const year = dateObj.getFullYear();
  const month = String(dateObj.getMonth() + 1).padStart(2, '0');
  const day = String(dateObj.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

/**
 * Platform-wide feature flag management — `feature_flags:manage_platform`,
 * `super_admin` only, live-checked server-side (same high-sensitivity
 * pattern `reconciliation:approve` uses).
 *
 * The whole page is already gated by this permission (the route itself
 * requires it — `app.routes.ts`), so unlike the Driver/Vehicle details
 * drawers elsewhere in this app, there's no *further* inner RBAC gate on
 * the Edit action here: reaching this page at all already means you hold
 * the permission every mutation below also requires.
 */
@Component({
  selector: 'lpg-platform-flags-page',
  standalone: true,
  imports: [
    SectionCardComponent,
    PageActionsDirective,
    HeaderTitlePortalDirective,
    PageHeaderComponent,
    ReactiveFormsModule,
    ButtonDirective,
    InputText,
    Drawer,
    DrawerA11yDirective,
    Select,
    DatePicker,
    DataGridComponent,
    FormFieldComponent,
    DetailListComponent,
    DetailItemComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="admin-page">
      <div class="page-header">
        <ng-template lpgHeaderTitlePortal>
          <lpg-page-header
            title="Platform Feature Flags"
            subtitle="Manage platform-wide feature flags and rollout percentages."
          />
        </ng-template>
      </div>

      <ng-template lpgPageActions>
        <button pButton (click)="openCreateDrawer()">
          <i class="pi pi-plus"></i><span>Create Flag</span>
        </button>
      </ng-template>

      <section class="grid-section">
        <lpg-data-grid
          [rows]="flags()"
          [columns]="columns"
          [loading]="loading()"
          ariaLabel="Feature flags"
        />
      </section>

      <!-- Create Flag Drawer -->
      <p-drawer
        [(visible)]="createDrawerVisible"
        position="right"
        [modal]="true"
        [closeOnEscape]="true"
        header="Create a flag"
        styleClass="w-full"
        [style]="{ width: '100%', maxWidth: 'var(--drawer-width)' }"
      >
        <ng-template #content>
          <form
            id="createFlagForm"
            [formGroup]="form"
            (ngSubmit)="submit()"
            novalidate
            class="dialog-form"
          >
            <div class="dialog-form__fields">
              <lpg-form-field
                label="Key"
                for="flag-key"
                [control]="form.controls.key"
                [messages]="{ required: 'Key is required.' }"
              >
                <input pInputText id="flag-key" type="text" formControlName="key" [fluid]="true" />
              </lpg-form-field>
              <lpg-form-field
                label="Description"
                for="flag-description"
                [control]="form.controls.description"
                [messages]="{ required: 'Description is required.' }"
              >
                <input
                  pInputText
                  id="flag-description"
                  type="text"
                  formControlName="description"
                  [fluid]="true"
                />
              </lpg-form-field>
              <lpg-form-field
                label="Rollout %"
                for="flag-rollout"
                [control]="form.controls.rolloutPercentage"
                [optional]="true"
              >
                <input
                  pInputText
                  id="flag-rollout"
                  type="number"
                  min="0"
                  max="100"
                  formControlName="rolloutPercentage"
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
                Create flag
              </button>
            </div>
          </form>
        </ng-template>
      </p-drawer>

      <!-- Flag Details Drawer -->
      <p-drawer
        header="Flag Details"
        [(visible)]="showDetailDrawer"
        (onHide)="closeDetails()"
        position="right"
        [modal]="true"
        styleClass="w-full"
        [style]="{ width: '100%', maxWidth: 'var(--drawer-width)' }"
      >
        <ng-template #content>
          @if (selectedFlag(); as flag) {
            @if (!editMode()) {
              <div class="detail-view">
                <div class="detail-view__fields">
                  <lpg-section-card heading="Details">
                    <lpg-detail-list>
                      <lpg-detail-item label="Key">{{ flag.key }}</lpg-detail-item>
                      <lpg-detail-item label="Description">{{ flag.description }}</lpg-detail-item>
                      <lpg-detail-item label="Default">{{
                        flag.is_enabled_by_default ? 'Enabled' : 'Disabled'
                      }}</lpg-detail-item>
                      <lpg-detail-item label="Rollout %">{{
                        flag.rollout_percentage ?? '—'
                      }}</lpg-detail-item>
                      <lpg-detail-item label="Starts At">{{
                        flag.starts_at ? formatTimestamp(flag.starts_at) : 'Not scheduled'
                      }}</lpg-detail-item>
                      <lpg-detail-item label="Ends At">{{
                        flag.ends_at ? formatTimestamp(flag.ends_at) : 'Not scheduled'
                      }}</lpg-detail-item>
                    </lpg-detail-list>
                  </lpg-section-card>
                </div>

                <div class="modal-actions">
                  <button pButton type="button" severity="secondary" (click)="closeDetails()">
                    Close
                  </button>
                  <button pButton type="button" (click)="startEdit()">
                    <i class="pi pi-pencil"></i>
                    <span>Edit</span>
                  </button>
                </div>
              </div>
            } @else {
              <form
                id="editFlagForm"
                [formGroup]="editForm"
                (ngSubmit)="saveEdit()"
                class="dialog-form"
              >
                <div class="dialog-form__fields">
                  <lpg-form-field
                    label="Default"
                    for="edit_default"
                    [control]="editForm.controls.isEnabledByDefault"
                  >
                    <p-select
                      [filter]="true"
                      [resetFilterOnHide]="true"
                      inputId="edit_default"
                      formControlName="isEnabledByDefault"
                      [options]="[
                        { label: 'Enabled', value: true },
                        { label: 'Disabled', value: false },
                      ]"
                      optionLabel="label"
                      optionValue="value"
                      [fluid]="true"
                    ></p-select>
                  </lpg-form-field>

                  <lpg-form-field
                    label="Rollout %"
                    for="edit_rollout"
                    [control]="editForm.controls.rolloutPercentage"
                    [optional]="true"
                  >
                    <input
                      pInputText
                      id="edit_rollout"
                      type="number"
                      min="0"
                      max="100"
                      formControlName="rolloutPercentage"
                      [fluid]="true"
                    />
                  </lpg-form-field>

                  <lpg-form-field
                    label="Starts at"
                    for="edit_starts_at"
                    [control]="editForm.controls.startsAt"
                    [optional]="true"
                  >
                    <p-datepicker
                      inputId="edit_starts_at"
                      formControlName="startsAt"
                      [showIcon]="true"
                      iconDisplay="input"
                      appendTo="body"
                      [fluid]="true"
                    ></p-datepicker>
                  </lpg-form-field>

                  <lpg-form-field
                    label="Ends at"
                    for="edit_ends_at"
                    [control]="editForm.controls.endsAt"
                    [optional]="true"
                  >
                    <p-datepicker
                      inputId="edit_ends_at"
                      formControlName="endsAt"
                      [showIcon]="true"
                      iconDisplay="input"
                      appendTo="body"
                      [fluid]="true"
                    ></p-datepicker>
                  </lpg-form-field>
                </div>

                <div class="modal-actions">
                  <button pButton type="button" severity="secondary" (click)="cancelEdit()">
                    Cancel
                  </button>
                  <button pButton type="submit" [disabled]="saving()">Save Changes</button>
                </div>
              </form>
            }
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
    `,
  ],
})
export class PlatformFlagsPage implements OnInit {
  private readonly formBuilder = inject(NonNullableFormBuilder);
  private readonly featureFlagService = inject(AdminFeatureFlagService);
  private readonly notify = inject(NotifyService);

  protected readonly formatTimestamp = formatTimestamp;

  protected readonly flags = signal<FeatureFlagResponse[]>([]);
  protected readonly loading = signal(false);
  protected readonly submitting = signal(false);
  protected readonly createDrawerVisible = signal(false);

  // Details drawer — view mode shows the flag's current state (with an
  // Edit button), edit mode swaps in a form covering default/rollout/
  // schedule. Each goes through its own backend endpoint, so saveEdit()
  // only calls whichever endpoint(s) actually changed.
  protected readonly showDetailDrawer = signal(false);
  protected readonly selectedFlag = signal<FeatureFlagResponse | null>(null);
  protected readonly editMode = signal(false);
  protected readonly saving = signal(false);

  protected readonly columns: DataGridColumn<FeatureFlagResponse>[] = [
    {
      field: 'key',
      header: 'Key',
      sortable: true,
      filterable: true,
      onLinkClick: (row) => this.openDetails(row),
    },
    { field: 'description', header: 'Description' },
    {
      field: 'is_enabled_by_default',
      header: 'Default',
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: {
        labelMap: { true: 'Enabled', false: 'Disabled' },
        severityMap: { true: 'success', false: 'secondary' },
      },
      // What the quick search matches and a CSV download holds.
      valueFormatter: (value) => (value ? 'Enabled' : 'Disabled'),
    },
    {
      field: 'rollout_percentage',
      header: 'Rollout %',
      numeric: true,
      valueFormatter: (value) => (value === null || value === undefined ? '—' : String(value)),
    },
  ];

  protected readonly form = this.formBuilder.group({
    key: ['', [Validators.required]],
    description: ['', [Validators.required]],
    rolloutPercentage: [null as number | null],
  });

  protected readonly editForm = this.formBuilder.group({
    isEnabledByDefault: [false, [Validators.required]],
    rolloutPercentage: [null as number | null],
    startsAt: this.formBuilder.control<Date | null>(null),
    endsAt: this.formBuilder.control<Date | null>(null),
  });

  ngOnInit(): void {
    this.reload();
  }

  private reload(): void {
    this.loading.set(true);
    this.featureFlagService.listFlags().subscribe({
      next: (flags) => {
        this.flags.set(flags);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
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
    const { key, description, rolloutPercentage } = this.form.getRawValue();

    this.featureFlagService.createFlag(key, description, false, rolloutPercentage).subscribe({
      next: () => {
        this.submitting.set(false);
        this.notify.success(`Flag "${key}" created.`);
        this.createDrawerVisible.set(false);
        this.form.reset();
        this.reload();
      },
      error: () => this.submitting.set(false),
    });
  }

  protected openDetails(flag: FeatureFlagResponse): void {
    this.selectedFlag.set(flag);
    this.editMode.set(false);
    this.showDetailDrawer.set(true);
  }

  protected closeDetails(): void {
    this.showDetailDrawer.set(false);
    this.editMode.set(false);
  }

  protected startEdit(): void {
    const flag = this.selectedFlag();
    if (!flag) return;
    this.editForm.reset({
      isEnabledByDefault: flag.is_enabled_by_default,
      rolloutPercentage: flag.rollout_percentage,
      startsAt: flag.starts_at ? new Date(flag.starts_at) : null,
      endsAt: flag.ends_at ? new Date(flag.ends_at) : null,
    });
    this.editMode.set(true);
  }

  protected cancelEdit(): void {
    this.editMode.set(false);
  }

  /** Calls whichever of the three backend endpoints (default, rollout,
   * schedule) the changed fields actually need — there's no single "update
   * everything" endpoint, so an unchanged field isn't sent. */
  protected saveEdit(): void {
    const flag = this.selectedFlag();
    if (!flag || this.editForm.invalid) return;

    const val = this.editForm.getRawValue();
    const newStartsAt = formatDateForApi(val.startsAt);
    const newEndsAt = formatDateForApi(val.endsAt);
    const defaultChanged = val.isEnabledByDefault !== flag.is_enabled_by_default;
    const rolloutChanged = val.rolloutPercentage !== flag.rollout_percentage;
    const scheduleChanged = newStartsAt !== flag.starts_at || newEndsAt !== flag.ends_at;

    if (!defaultChanged && !rolloutChanged && !scheduleChanged) {
      this.editMode.set(false);
      return;
    }

    const requests: Observable<void>[] = [];
    if (defaultChanged) {
      requests.push(this.featureFlagService.setEnabledByDefault(flag.key, val.isEnabledByDefault));
    }
    if (rolloutChanged) {
      requests.push(this.featureFlagService.setRolloutPercentage(flag.key, val.rolloutPercentage));
    }
    if (scheduleChanged) {
      requests.push(this.featureFlagService.schedule(flag.key, newStartsAt, newEndsAt));
    }

    this.saving.set(true);
    forkJoin(requests.length > 0 ? requests : [of(undefined)]).subscribe({
      next: () => {
        this.featureFlagService.listFlags().subscribe({
          next: (flags) => {
            this.flags.set(flags);
            this.selectedFlag.set(flags.find((f) => f.key === flag.key) ?? null);
            this.editMode.set(false);
            this.saving.set(false);
            this.notify.success(`Flag "${flag.key}" updated.`);
          },
        });
      },
      error: () => this.saving.set(false),
    });
  }
}
