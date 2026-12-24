import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ConfirmationService } from 'primeng/api';
import { ButtonDirective } from 'primeng/button';
import { Drawer } from 'primeng/drawer';
import { IconField } from 'primeng/iconfield';
import { InputIcon } from 'primeng/inputicon';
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
  DrawerA11yDirective,
  ExportButtonComponent,
  FormFieldComponent,
  HeaderTitlePortalDirective,
  PageActionsDirective,
  PageHeaderComponent,
  SectionCardComponent,
  StatusChipCell,
} from '@lpg/shared/ui';
import { DataGridComponent, rowActionsColumn, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import { PERMISSION_CHECKER, notBlank } from '@lpg/shared/util';
import {
  ACCOUNT_PATTERN,
  EMPTY_VENDOR_FORM,
  GSTIN_PATTERN,
  GST_STATES,
  IFSC_PATTERN,
  OMC_OPTIONS,
  PAN_PATTERN,
  PINCODE_PATTERN,
  omcLabel,
  optionalIdentifier,
  toVendorForm,
  toVendorRequest,
  type OmcCode,
} from './vendor-form';

type DrawerMode = 'add' | 'edit' | 'view';

/**
 * The agency's cylinder suppliers (feature 84): OMCs, their bottling plants and
 * depots. Goods receipt picks one of these. Anyone who can read inventory sees
 * the list; adding, editing and deactivating need `tenant:configure`.
 */
@Component({
  selector: 'lpg-vendors-page',
  standalone: true,
  imports: [
    ExportButtonComponent,
    PageActionsDirective,
    HeaderTitlePortalDirective,
    ReactiveFormsModule,
    ButtonDirective,
    InputText,
    Textarea,
    DataGridComponent,
    FormFieldComponent,
    PageHeaderComponent,
    SectionCardComponent,
    DetailListComponent,
    DetailItemComponent,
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
            title="Vendors"
            subtitle="The OMCs, plants and depots you receive cylinders from."
          />
        </ng-template>
      </div>

      @if (vendors().length > 0) {
        @if (canManage()) {
          <ng-template lpgPageActions>
            <button pButton (click)="openAdd()">
              <i class="pi pi-plus"></i><span>Add vendor</span>
            </button>
          </ng-template>
        }
        <div class="data-toolbar">
          <div class="data-toolbar__filters">
            <p-iconfield>
              <p-inputicon class="pi pi-search" />
              <input
                pInputText
                type="text"
                aria-label="Search vendors"
                placeholder="Search vendors..."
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

      @if (!loading() && !loadError() && vendors().length === 0) {
        <div class="empty-state">
          <i class="pi pi-shop empty-state__icon"></i>
          <p class="empty-state__title">No vendors yet</p>
          @if (canManage()) {
            <p class="empty-state__description">
              Add the OMC plants and depots you receive cylinders from. You choose one every time
              you record a goods receipt.
            </p>
            <button pButton class="mt-4" (click)="openAdd()">
              <i class="pi pi-plus"></i><span>Add vendor</span>
            </button>
          } @else {
            <p class="empty-state__description">
              Ask an admin to add the plants and depots you receive cylinders from. Goods receipts
              need one.
            </p>
          }
        </div>
      } @else {
        <section class="grid-section">
          <lpg-data-grid
            [rows]="vendors()"
            [columns]="columns()"
            [loading]="loading()"
            [error]="loadError()"
            (retry)="reload()"
            [searchQuery]="searchQuery()"
            ariaLabel="Vendors"
          />
        </section>
      }

      <p-drawer
        [(visible)]="drawerVisible"
        position="right"
        [modal]="true"
        [closeOnEscape]="true"
        [header]="drawerHeader()"
        styleClass="w-full"
        [style]="{ width: '100%', maxWidth: 'var(--drawer-width-wide)' }"
      >
        <ng-template #content>
          @if (mode() === 'view' && selected(); as vendor) {
            <div class="detail-view">
              <div class="detail-view__fields">
                <lpg-section-card heading="Supplier">
                  <lpg-detail-list>
                    <lpg-detail-item label="OMC">{{ omcLabel(vendor.omc) }}</lpg-detail-item>
                    <lpg-detail-item label="Plant code">{{
                      vendor.plant_code ?? '—'
                    }}</lpg-detail-item>
                    <lpg-detail-item label="Status">{{
                      vendor.is_active ? 'Active' : 'Inactive'
                    }}</lpg-detail-item>
                  </lpg-detail-list>
                </lpg-section-card>
                <lpg-section-card heading="Contact and address">
                  <lpg-detail-list>
                    <lpg-detail-item label="Contact person">{{
                      vendor.contact_person ?? '—'
                    }}</lpg-detail-item>
                    <lpg-detail-item label="Phone">{{ vendor.phone }}</lpg-detail-item>
                    <lpg-detail-item label="Email">{{ vendor.email ?? '—' }}</lpg-detail-item>
                    <lpg-detail-item label="Address">{{
                      vendor.address_line ?? '—'
                    }}</lpg-detail-item>
                    <lpg-detail-item label="City">{{ vendor.city ?? '—' }}</lpg-detail-item>
                    <lpg-detail-item label="State">{{ vendor.state_name ?? '—' }}</lpg-detail-item>
                    <lpg-detail-item label="PIN code">{{ vendor.pincode ?? '—' }}</lpg-detail-item>
                  </lpg-detail-list>
                </lpg-section-card>
                <lpg-section-card heading="Tax and payment">
                  <lpg-detail-list>
                    <lpg-detail-item label="GSTIN">{{ vendor.gstin ?? '—' }}</lpg-detail-item>
                    <lpg-detail-item label="PAN">{{ vendor.pan ?? '—' }}</lpg-detail-item>
                    <lpg-detail-item label="Payment terms">{{
                      vendor.payment_terms ?? '—'
                    }}</lpg-detail-item>
                    <lpg-detail-item label="Bank">{{ vendor.bank_name ?? '—' }}</lpg-detail-item>
                    <lpg-detail-item label="Account number">{{
                      vendor.bank_account_masked ?? '—'
                    }}</lpg-detail-item>
                    <lpg-detail-item label="IFSC">{{ vendor.bank_ifsc ?? '—' }}</lpg-detail-item>
                  </lpg-detail-list>
                </lpg-section-card>
                @if (vendor.notes) {
                  <lpg-section-card heading="Notes">
                    <p class="page-lede">{{ vendor.notes }}</p>
                  </lpg-section-card>
                }
              </div>
              <div class="modal-actions">
                <button pButton type="button" severity="secondary" (click)="closeDrawer()">
                  Close
                </button>
              </div>
            </div>
          } @else {
            <form
              id="vendorForm"
              [formGroup]="form"
              (ngSubmit)="submit()"
              novalidate
              class="dialog-form"
            >
              <div class="dialog-form__fields">
                <lpg-section-card heading="Supplier">
                  <lpg-form-field
                    label="Name"
                    for="vendor-name"
                    [control]="form.controls.name"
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
                    [control]="form.controls.omc"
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
                </lpg-section-card>

                <lpg-section-card heading="Contact and address">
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
                    [control]="form.controls.phone"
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
                  <lpg-form-field
                    label="Email"
                    for="vendor-email"
                    [control]="form.controls.email"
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
                    [control]="form.controls.pincode"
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
                </lpg-section-card>

                <lpg-section-card heading="Tax and payment">
                  <lpg-form-field
                    label="GSTIN"
                    for="vendor-gstin"
                    [control]="form.controls.gstin"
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
                    [control]="form.controls.pan"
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
                    [control]="form.controls.bankAccountNumber"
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
                    [control]="form.controls.bankIfsc"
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
                </lpg-section-card>

                <lpg-section-card heading="Notes">
                  <lpg-form-field label="Notes" for="vendor-notes">
                    <textarea
                      pTextarea
                      id="vendor-notes"
                      rows="3"
                      formControlName="notes"
                      [fluid]="true"
                    ></textarea>
                  </lpg-form-field>
                </lpg-section-card>
              </div>
              <div class="modal-actions">
                <button pButton type="button" severity="secondary" (click)="closeDrawer()">
                  Cancel
                </button>
                <button pButton type="submit" [disabled]="submitting()">
                  @if (submitting()) {
                    <i class="pi pi-spin pi-spinner"></i>
                  }
                  {{ mode() === 'add' ? 'Add vendor' : 'Save changes' }}
                </button>
              </div>
            </form>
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
export class VendorsPage implements OnInit {
  private readonly grid = viewChild(DataGridComponent);
  private readonly formBuilder = inject(NonNullableFormBuilder);
  private readonly vendorService = inject(VendorService);
  private readonly notify = inject(NotifyService);
  private readonly confirmation = inject(ConfirmationService);
  private readonly permissions = inject(PERMISSION_CHECKER);

  protected readonly omcOptions = [...OMC_OPTIONS];
  protected readonly states = [...GST_STATES];
  protected readonly omcLabel = omcLabel;

  protected readonly vendors = signal<VendorResponse[]>([]);
  protected readonly loading = signal(false);
  protected readonly loadError = signal<string | null>(null);
  protected readonly searchQuery = signal('');

  protected readonly drawerVisible = signal(false);
  protected readonly mode = signal<DrawerMode>('add');
  protected readonly selected = signal<VendorResponse | null>(null);
  protected readonly submitting = signal(false);

  /** Only an admin may add, edit or deactivate; everyone else reads. */
  protected readonly canManage = computed(
    () => this.permissions()?.permissions?.has('tenant:configure') ?? false,
  );

  protected readonly drawerHeader = computed(() => {
    switch (this.mode()) {
      case 'add':
        return 'Add a vendor';
      case 'edit':
        return 'Edit vendor';
      default:
        return this.selected()?.name ?? 'Vendor';
    }
  });

  protected readonly columns = computed<DataGridColumn<VendorResponse>[]>(() => {
    const columns: DataGridColumn<VendorResponse>[] = [
      {
        field: 'name',
        header: 'Name',
        sortable: true,
        filterable: true,
        flex: 2,
        onLinkClick: (row) => this.open(row),
      },
      {
        field: 'omc',
        header: 'OMC',
        sortable: true,
        filterable: true,
        valueFormatter: (value) => omcLabel(String(value)),
      },
      { field: 'plant_code', header: 'Plant code', sortable: true, filterable: true },
      { field: 'city', header: 'City', sortable: true, filterable: true },
      { field: 'phone', header: 'Phone', filterable: true },
      {
        field: 'is_active',
        header: 'Status',
        sortable: true,
        cellRenderer: StatusChipCell,
        cellRendererParams: {
          labelMap: { true: 'Active', false: 'Inactive' },
          severityMap: { true: 'success', false: 'secondary' },
        },
        valueFormatter: (value) => (value ? 'Active' : 'Inactive'),
      },
    ];
    if (this.canManage()) {
      columns.push(
        rowActionsColumn<VendorResponse>([
          {
            icon: (row) => (row.is_active ? 'pi pi-ban' : 'pi pi-check-circle'),
            text: (row) => (row.is_active ? 'Deactivate' : 'Activate'),
            severity: (row) => (row.is_active ? 'danger' : 'primary'),
            label: (row) => `${row.is_active ? 'Deactivate' : 'Activate'} ${row.name}`,
            onAction: (row) => this.toggleActive(row),
          },
        ]),
      );
    }
    return columns;
  });

  protected readonly form = this.formBuilder.group({
    name: ['', [Validators.required, notBlank]],
    omc: ['' as OmcCode | '', [Validators.required]],
    plantCode: [''],
    contactPerson: [''],
    phone: ['', [Validators.required, Validators.pattern(/^[+0-9\s()-]{8,20}$/)]],
    email: ['', [Validators.email]],
    addressLine: [''],
    city: [''],
    state: [''],
    pincode: ['', [optionalIdentifier(PINCODE_PATTERN, 'Enter a 6-digit PIN code.')]],
    gstin: ['', [optionalIdentifier(GSTIN_PATTERN, 'Enter a valid GSTIN.')]],
    pan: ['', [optionalIdentifier(PAN_PATTERN, 'Enter a valid PAN.')]],
    paymentTerms: [''],
    bankName: [''],
    bankAccountNumber: ['', [optionalIdentifier(ACCOUNT_PATTERN, 'Enter the account number.')]],
    bankIfsc: ['', [optionalIdentifier(IFSC_PATTERN, 'Enter a valid IFSC.')]],
    notes: [''],
  });

  ngOnInit(): void {
    this.reload();
  }

  protected exportCsv(): void {
    this.grid()?.exportCsv('vendors');
  }

  protected reload(): void {
    this.loading.set(true);
    this.loadError.set(null);
    this.vendorService.listVendors().subscribe({
      next: (vendors) => {
        this.vendors.set(vendors);
        this.loading.set(false);
      },
      error: (error: unknown) => {
        this.loadError.set(errorMessageFor(error));
        this.loading.set(false);
      },
    });
  }

  protected openAdd(): void {
    this.form.reset(EMPTY_VENDOR_FORM);
    this.selected.set(null);
    this.mode.set('add');
    this.drawerVisible.set(true);
  }

  /** The name link: an admin edits, anyone else reads. */
  protected open(vendor: VendorResponse): void {
    this.selected.set(vendor);
    if (this.canManage()) {
      this.form.reset(toVendorForm(vendor));
      this.mode.set('edit');
    } else {
      this.mode.set('view');
    }
    this.drawerVisible.set(true);
  }

  protected closeDrawer(): void {
    this.drawerVisible.set(false);
  }

  protected submit(): void {
    if (this.submitting()) {
      return;
    }
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }

    const body = toVendorRequest(this.form.getRawValue());
    const editing = this.mode() === 'edit' ? this.selected() : null;
    const request = editing
      ? this.vendorService.updateVendor(editing.id, body)
      : this.vendorService.createVendor(body);

    this.submitting.set(true);
    request.subscribe({
      next: (saved) => {
        this.submitting.set(false);
        this.notify.success(`Vendor "${saved.name}" ${editing ? 'updated' : 'added'}.`);
        this.drawerVisible.set(false);
        this.reload();
      },
      error: () => this.submitting.set(false),
    });
  }

  protected toggleActive(vendor: VendorResponse): void {
    if (!vendor.is_active) {
      this.setActive(vendor, true);
      return;
    }
    this.confirmation.confirm({
      header: 'Deactivate vendor?',
      message: `"${vendor.name}" will no longer be offered on new goods receipts. Receipts already recorded keep it. You can activate it again later.`,
      acceptLabel: 'Deactivate',
      rejectLabel: 'Cancel',
      acceptButtonStyleClass: 'p-button-danger',
      accept: () => this.setActive(vendor, false),
    });
  }

  private setActive(vendor: VendorResponse, nextActive: boolean): void {
    this.vendorService.setActive(vendor.id, nextActive).subscribe({
      next: () => {
        this.notify.success(`"${vendor.name}" ${nextActive ? 'activated' : 'deactivated'}.`);
        this.reload();
      },
    });
  }
}
