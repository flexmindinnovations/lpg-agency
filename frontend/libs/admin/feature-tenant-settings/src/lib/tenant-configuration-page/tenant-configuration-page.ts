import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ButtonDirective } from 'primeng/button';
import { InputText } from 'primeng/inputtext';
import { Select } from 'primeng/select';
import { Drawer } from 'primeng/drawer';
import { IconField } from 'primeng/iconfield';
import { InputIcon } from 'primeng/inputicon';
import {
  AdminTenantConfigurationService,
  NotifyService,
  type TenantConfigurationResponse,
} from '@lpg/shared/data-access';
import {
  DrawerA11yDirective,
  ExportButtonComponent,
  FormFieldComponent,
  HeaderTitlePortalDirective,
  InfoTipComponent,
  PageActionsDirective,
  PageHeaderComponent,
  formatTimestamp,
} from '@lpg/shared/ui';
import { DataGridComponent, type DataGridColumn } from '@lpg/shared/ui/data-grid';

/** The recognized config-key catalog, each with a human-readable label and
 * a description of what it controls — mirrors the backend's
 * `RECOGNIZED_CONFIG_KEYS` (`domain/tenant/tenant_configuration.py`). Order
 * here is display order in the "Set a configuration value" dropdown. */
const CONFIG_KEY_INFO: Record<string, { label: string; description: string }> = {
  gst_rate_percent: {
    label: 'GST Rate (%)',
    description:
      'The GST tax rate applied when computing invoice tax at issuance (BR-16). Historized so a past invoice stays reproducible against the rate that was actually in effect when it was issued.',
  },
  prices_include_gst: {
    label: 'Prices Include GST',
    description:
      'Whether the prices under Cylinders & Prices already include GST — defaults to off (absent = exclusive): prices are before GST and invoices, payment links and cancellation charges add GST on top. Set to true if your prices already include GST; the invoice then works out the taxable value and CGST/SGST or IGST inside the price, so the customer pays exactly the listed price.',
  },
  cancellation_fee_amount: {
    label: 'Cancellation Fee Amount',
    description:
      "Flat fee charged to a customer when an order is cancelled, per the tenant's cancellation policy. GST is added on top unless Prices Include GST is on.",
  },
  credit_limit_default: {
    label: 'Default Credit Limit',
    description:
      "Default outstanding-balance credit limit applied to a customer's account when no more specific override exists.",
  },
  ai_gateway_enabled: {
    label: 'AI Gateway Enabled',
    description:
      'Tenant opt-in for the AI Command Center (ADR-045) — defaults to off (any falsy or absent value). Set to true to enable; set to false to disable. Live-verified: a value of the literal text "false" is correctly read as disabled, not truthy.',
  },
  ai_daily_token_budget: {
    label: 'AI Daily Token Budget',
    description:
      "Optional override of the AI Command Center's daily token ceiling — falls back to a platform default (100,000) when unset. A whole number, e.g. 50000.",
  },
  auto_assignment_enabled: {
    label: 'Auto-Assign Driver Enabled',
    description:
      'Tenant opt-in for zero-click automatic driver assignment on order confirmation — defaults to off (any falsy or absent value). When enabled, a just-confirmed order with an eligible idle driver in its own branch is assigned automatically; otherwise it falls back to manual assignment exactly as today, with a staff notification if nothing was eligible. Set to true to enable; set to false to disable.',
  },
  stale_unassigned_order_hours: {
    label: 'Stale Unassigned Order Alert (Hours)',
    description:
      'How many hours an order may sit confirmed with no driver assigned before branch staff are alerted — a tuning knob, not an on/off switch (this alert is a pure notification, not a mutation, so it has no kill switch). Falls back to a platform default (4 hours) when unset. A whole number, e.g. 6.',
  },
  refill_nudge_enabled: {
    label: 'Refill Nudge Enabled',
    description:
      'Tenant opt-in for the proactive "time for a refill?" customer nudge (AI Operational Intelligence) — defaults to off (any falsy or absent value). The refill-due prediction itself always runs; this only controls whether a customer is notified. Set to true to enable; set to false to disable.',
  },
  refill_nudge_lead_days: {
    label: 'Refill Nudge Lead Time (Days)',
    description:
      "How many days before a customer's predicted refill date to send the nudge. Falls back to a platform default (3 days) when unset. A whole number, e.g. 3.",
  },
  refill_nudge_min_gap_days: {
    label: 'Refill Nudge Minimum Gap (Days)',
    description:
      "Minimum days since a customer's last delivery before the refill nudge will ever fire — a sanity floor against a short/noisy predicted interval, not an enforced booking rule. Falls back to a platform default (5 days) when unset. A whole number, e.g. 5.",
  },
  omc_rate_ingestion_enabled: {
    label: 'OMC Rate Ingestion Enabled',
    description:
      'Tenant opt-in for the monthly OMC rate-fetch cron (AI Operational Intelligence) — defaults to off. No working rate source exists yet (every public OMC page is bot-protected or has no LPG data), so this currently has no effect even when enabled; the review-queue pipeline itself is otherwise ready. Set to true to enable; set to false to disable.',
  },
  omc_provider: {
    label: 'OMC Provider',
    description:
      'Which OMC (e.g. "IOCL", "HPCL", "BPCL") this tenant buys from — passed to the rate source once a working adapter exists.',
  },
  omc_city: {
    label: 'OMC Rate City',
    description: "Which city's published OMC rates apply to this tenant.",
  },
  route_optimization_enabled: {
    label: 'Route Optimization Enabled',
    description:
      'Tenant opt-in for "Optimise stop order" on the Dispatch Board (AI Operational Intelligence) — defaults to off; the button stays hidden until this is set. A deterministic nearest-neighbour + 2-opt reorder of a route\'s pending stops by estimated distance, not a trained model. Set to true to enable; set to false to disable.',
  },
  whatsapp_ai_enabled: {
    label: 'WhatsApp Assistant Enabled',
    description:
      'For the platform\'s shared WhatsApp number only — defaults to off. While off, messages to that number are logged but not answered. An agency with its own number uses the switch under Settings > WhatsApp instead. Uses the same daily AI token budget as the AI Command Center. Set to true to enable; set to false to disable.',
  },
  route_cutoff_time: {
    label: 'Route Cutoff Time',
    description:
      "Route-based dispatch: the time of day, as HH:MM in India time (for example 09:30), after which a new order no longer joins that day's routes and moves to the next day; the customer is told. A route's own cutoff overrides it. Leave unset and routes never close by themselves.",
  },
  whatsapp_phone_number_id: {
    label: 'WhatsApp Phone Number ID',
    description:
      "The Meta WhatsApp Business phone number ID your customers message (from Meta's WhatsApp Manager, not the phone number itself). Messages to this number are routed to this agency. A number set on two agencies routes to neither.",
  },
};

const RECOGNIZED_CONFIG_KEYS = [
  'gst_rate_percent',
  'prices_include_gst',
  'cancellation_fee_amount',
  'credit_limit_default',
  'ai_gateway_enabled',
  'ai_daily_token_budget',
  'auto_assignment_enabled',
  'stale_unassigned_order_hours',
  'refill_nudge_enabled',
  'refill_nudge_lead_days',
  'refill_nudge_min_gap_days',
  'omc_rate_ingestion_enabled',
  'omc_provider',
  'omc_city',
  'route_optimization_enabled',
  'route_cutoff_time',
  'whatsapp_ai_enabled',
  'whatsapp_phone_number_id',
] as const;

/** Best-effort label for a config key the frontend's catalog doesn't
 * recognize yet — the backend allows new keys without a schema change
 * (`config_value` is jsonb), so the frontend catalog can legitimately lag
 * behind. Falls back to a naive Title Case of the raw key rather than
 * showing nothing. */
function humanizeConfigKey(key: string): string {
  return (
    CONFIG_KEY_INFO[key]?.label ??
    key
      .split('_')
      .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
      .join(' ')
  );
}

/** AG Grid cell renderer for the config-key column: an info button (the
 * key's description) followed by its human-readable label — the raw
 * `gst_rate_percent`-style key is never the only thing shown. */
@Component({
  selector: 'lpg-config-key-cell',
  standalone: true,
  imports: [InfoTipComponent],
  template: `
    <div style="display: flex; align-items: center; gap: 0.5rem; height: 100%;">
      @if (description()) {
        <lpg-info-tip [text]="description()" />
      }
      <span>{{ label() }}</span>
    </div>
  `,
})
class ConfigKeyCell {
  protected readonly label = signal('');
  protected readonly description = signal('');

  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- AG Grid's ICellRendererParams
  agInit(params: any): void {
    const key = String(params.value ?? '');
    this.label.set(humanizeConfigKey(key));
    this.description.set(CONFIG_KEY_INFO[key]?.description ?? '');
  }
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  refresh(params: any): boolean {
    this.agInit(params);
    return true;
  }
}

/**
 * Tenant configuration history + set-new-value drawer — `tenant:configure`.
 *
 * Historized (BR-31): "setting" a value always adds a new row with a later
 * `effective_from`, it never edits an existing one — the grid below shows
 * the full history, not just the current value.
 */
@Component({
  selector: 'lpg-tenant-configuration-page',
  standalone: true,
  imports: [
    ExportButtonComponent,
    PageActionsDirective,
    HeaderTitlePortalDirective,
    RouterLink,
    ReactiveFormsModule,
    ButtonDirective,
    InputText,
    DataGridComponent,
    FormFieldComponent,
    PageHeaderComponent,
    Select,
    Drawer,
    DrawerA11yDirective,
    IconField,
    InputIcon,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="admin-page">
      <div class="page-header">
        <ng-template lpgHeaderTitlePortal>
          <lpg-page-header
            title="Tenant Configuration"
            subtitle="GST rates, credit limits and other settings."
          />
        </ng-template>
      </div>
      <p class="page-note">
        Values are historized — setting a new value never overwrites the previous one.
      </p>

      <div class="structured-editors">
        <span class="structured-editors__label">Structured editors:</span>
        <a routerLink="/settings/configuration/tdt-rating" class="structured-editors__link">
          <i class="pi pi-star-fill" aria-hidden="true"></i>
          TDT Rating (bands &amp; fine schedule)
        </a>
      </div>

      @if (entries().length > 0) {
        <ng-template lpgPageActions>
          <button pButton (click)="openCreateDrawer()">
            <i class="pi pi-plus"></i><span>Set Value</span>
          </button>
        </ng-template>
        <div class="data-toolbar">
          <div class="data-toolbar__filters">
            <p-iconfield>
              <p-inputicon class="pi pi-search" />
              <input
                pInputText
                type="text"
                aria-label="Search configuration"
                placeholder="Search configuration..."
                class="w-full"
                [value]="searchQuery()"
                (input)="searchQuery.set($any($event.target).value)"
              />
            </p-iconfield>
            <span class="data-toolbar__spacer"></span>
            <lpg-export-button (export)="exportCsv()" />
          </div>
        </div>
      }

      @if (!loading() && entries().length === 0) {
        <div class="empty-state">
          <i class="pi pi-sliders-h empty-state__icon"></i>
          <p class="empty-state__title">No configuration values</p>
          <p class="empty-state__description">Set the first configuration value to get started.</p>
          <button pButton class="mt-4" (click)="openCreateDrawer()">
            <i class="pi pi-plus"></i><span>Set Value</span>
          </button>
        </div>
      } @else {
        <section class="grid-section">
          <lpg-data-grid
            [rows]="entries()"
            [columns]="columns"
            [loading]="loading()"
            [searchQuery]="searchQuery()"
            ariaLabel="Tenant configuration history"
          />
        </section>
      }

      <!-- Set Configuration Value Drawer -->
      <p-drawer
        [(visible)]="createDrawerVisible"
        position="right"
        [modal]="true"
        [closeOnEscape]="true"
        header="Set a configuration value"
        styleClass="w-full"
        [style]="{ width: '100%', maxWidth: 'var(--drawer-width)' }"
      >
        <ng-template #content>
          <form
            id="setConfigForm"
            [formGroup]="form"
            (ngSubmit)="submit()"
            novalidate
            class="dialog-form"
          >
            <div class="dialog-form__fields">
              <p class="page-lede">
                This creates a new historized entry — the previous value is preserved.
              </p>

              <lpg-form-field
                label="Key"
                for="config-key"
                [control]="form.controls.configKey"
                [messages]="{ required: 'Configuration key is required.' }"
              >
                <p-select
                  [filter]="true"
                  [resetFilterOnHide]="true"
                  inputId="config-key"
                  formControlName="configKey"
                  [options]="recognizedKeys"
                  optionLabel="label"
                  optionValue="value"
                  appendTo="body"
                  [fluid]="true"
                >
                </p-select>
              </lpg-form-field>

              <lpg-form-field
                label="Value"
                for="config-value"
                [control]="form.controls.configValue"
                [messages]="{ required: 'Value is required.' }"
              >
                <input
                  pInputText
                  id="config-value"
                  type="text"
                  formControlName="configValue"
                  placeholder="e.g. 18"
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
                Save value
              </button>
            </div>
          </form>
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

      .page-note {
        margin: 0 0 var(--spacing-sm) 0;
        color: var(--color-text-secondary);
        font-size: var(--typography-caption-font-size);
      }

      /* Structured editors — a small number of config keys (arrays of
         bands/rules, not a single scalar) get a dedicated sub-form instead
         of the generic "Set Value" drawer's single-line input; linked from
         here rather than added as a new top-level nav entry. */
      .structured-editors {
        display: flex;
        align-items: center;
        gap: var(--spacing-sm);
        margin-block-end: var(--spacing-md);
      }

      .structured-editors__label {
        font-size: var(--typography-caption-font-size);
        color: var(--color-text-secondary);
      }

      .structured-editors__link {
        display: inline-flex;
        align-items: center;
        gap: var(--spacing-xs);
        padding: var(--spacing-xs) var(--spacing-sm);
        border: var(--border-width) solid var(--color-border-default);
        border-radius: var(--radius-full);
        font-size: var(--typography-caption-font-size);
        color: var(--color-text-primary);
        text-decoration: none;
        transition: border-color var(--motion-duration-small) var(--motion-easing-emphasized);
      }

      .structured-editors__link:hover {
        border-color: var(--color-action-primary);
        color: var(--color-action-primary);
      }

      .structured-editors__link i {
        color: var(--color-status-warning);
      }
    `,
  ],
})
export class TenantConfigurationPage implements OnInit {
  private readonly grid = viewChild(DataGridComponent);

  /** DA-14: the grid as shown (filtered, sorted, formatted) as a CSV file. */
  protected exportCsv(): void {
    this.grid()?.exportCsv('tenant-configuration');
  }

  private readonly formBuilder = inject(NonNullableFormBuilder);
  private readonly configService = inject(AdminTenantConfigurationService);
  private readonly notify = inject(NotifyService);

  protected readonly entries = signal<TenantConfigurationResponse[]>([]);
  protected readonly loading = signal(false);
  protected readonly searchQuery = signal('');
  protected readonly submitting = signal(false);
  protected readonly createDrawerVisible = signal(false);
  protected readonly recognizedKeys = RECOGNIZED_CONFIG_KEYS.map((key) => ({
    label: CONFIG_KEY_INFO[key].label,
    value: key,
  }));

  protected readonly columns: DataGridColumn<TenantConfigurationResponse>[] = [
    {
      field: 'config_key',
      header: 'Key',
      sortable: true,
      filterable: true,
      cellRenderer: ConfigKeyCell,
    },
    {
      field: 'config_value',
      header: 'Value',
      valueFormatter: (value) => JSON.stringify(value),
    },
    {
      field: 'effective_from',
      header: 'Effective From',
      sortable: true,
      valueFormatter: (value) => formatTimestamp(value),
    },
  ];

  protected readonly form = this.formBuilder.group({
    configKey: ['', [Validators.required]],
    configValue: ['', [Validators.required]],
  });

  ngOnInit(): void {
    this.reload();
  }

  private reload(): void {
    this.loading.set(true);
    this.configService.listConfiguration().subscribe({
      next: (entries) => {
        this.entries.set(entries);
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
    const { configKey, configValue } = this.form.getRawValue();

    this.configService.setConfiguration(configKey, configValue).subscribe({
      next: () => {
        this.submitting.set(false);
        this.notify.success(`"${humanizeConfigKey(configKey)}" saved.`);
        this.createDrawerVisible.set(false);
        this.form.reset();
        this.reload();
      },
      // Error toast is handled globally by globalErrorToastInterceptor.
      error: () => this.submitting.set(false),
    });
  }
}
