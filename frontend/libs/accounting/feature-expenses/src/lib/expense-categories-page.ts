import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ButtonDirective } from 'primeng/button';
import { Dialog } from 'primeng/dialog';
import { InputText } from 'primeng/inputtext';
import {
  ExpenseCategoryService,
  NotifyService,
  errorMessageFor,
  type ExpenseCategoryResponse,
} from '@lpg/shared/data-access';
import {
  FormFieldComponent,
  HeaderTitlePortalDirective,
  PageActionsDirective,
  PageHeaderComponent,
  StatusChipCell,
} from '@lpg/shared/ui';
import { DataGridComponent, rowActionsColumn, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import { notBlank } from '@lpg/shared/util';

type CategoryRow = ExpenseCategoryResponse & { state: 'active' | 'off' };

const STATE_LABELS = { active: 'Active', off: 'Switched off' };
const STATE_SEVERITIES = { active: 'success', off: 'secondary' };

/** The longest name the server accepts. */
const NAME_MAX = 100;

/**
 * Expense categories (feature 87): what an agency sorts its spending under,
 * started from a standard list. Agency admins add, rename and switch categories
 * off here. A category is never deleted: switched off, it is not offered for new
 * expenses but stays on the old ones, and can be switched on again.
 */
@Component({
  selector: 'lpg-expense-categories-page',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    ButtonDirective,
    Dialog,
    InputText,
    DataGridComponent,
    FormFieldComponent,
    HeaderTitlePortalDirective,
    PageActionsDirective,
    PageHeaderComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="admin-page">
      <div class="page-header">
        <ng-template lpgHeaderTitlePortal>
          <lpg-page-header
            title="Expense categories"
            subtitle="What your spending is sorted under. Switch one off to stop using it; old expenses keep it."
          />
        </ng-template>
      </div>

      <ng-template lpgPageActions>
        <button pButton (click)="openAdd()">
          <i class="pi pi-plus"></i><span>Add category</span>
        </button>
      </ng-template>

      <section class="grid-section">
        <lpg-data-grid
          [rows]="rows()"
          [columns]="columns"
          [loading]="loading()"
          [error]="loadError()"
          (retry)="reload()"
          emptyTitle="No categories yet"
          emptyMessage="Add the first category, such as Fuel or Rent."
          ariaLabel="Expense categories"
        />
      </section>
    </div>

    <p-dialog
      [visible]="dialogOpen()"
      (visibleChange)="!$event && dialogOpen.set(false)"
      [header]="editing() ? 'Rename category' : 'Add a category'"
      [modal]="true"
      [style]="{ width: '28rem', maxWidth: '95vw' }"
    >
      <form [formGroup]="form" (ngSubmit)="submit()" novalidate class="dialog-form">
        <div class="dialog-form__fields">
          <lpg-form-field
            label="Name"
            for="category-name"
            [control]="form.controls.name"
            [messages]="{
              required: 'Enter a name.',
              maxlength: 'Keep it to ' + nameMax + ' characters.',
            }"
          >
            <input
              pInputText
              id="category-name"
              type="text"
              [maxlength]="nameMax"
              formControlName="name"
              [fluid]="true"
            />
          </lpg-form-field>
        </div>
        <div class="modal-actions">
          <button pButton type="button" severity="secondary" (click)="dialogOpen.set(false)">
            Cancel
          </button>
          <button pButton type="submit" [disabled]="busy()">
            {{ editing() ? 'Save' : 'Add category' }}
          </button>
        </div>
      </form>
    </p-dialog>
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
export class ExpenseCategoriesPage implements OnInit {
  private readonly formBuilder = inject(NonNullableFormBuilder);
  private readonly service = inject(ExpenseCategoryService);
  private readonly notify = inject(NotifyService);

  protected readonly nameMax = NAME_MAX;
  protected readonly categories = signal<ExpenseCategoryResponse[]>([]);
  protected readonly loading = signal(false);
  protected readonly loadError = signal<string | null>(null);
  protected readonly dialogOpen = signal(false);
  protected readonly editing = signal<ExpenseCategoryResponse | null>(null);
  protected readonly busy = signal(false);

  protected readonly form = this.formBuilder.group({
    name: ['', [Validators.required, notBlank, Validators.maxLength(NAME_MAX)]],
  });

  protected readonly rows = computed<CategoryRow[]>(() =>
    this.categories().map((category) => ({
      ...category,
      state: category.is_active ? 'active' : 'off',
    })),
  );

  protected readonly columns: DataGridColumn<CategoryRow>[] = [
    {
      field: 'name',
      header: 'Category',
      sortable: true,
      filterable: true,
      flex: 3,
      onLinkClick: (row) => this.openRename(row),
    },
    {
      field: 'state',
      header: 'Status',
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: { labelMap: STATE_LABELS, severityMap: STATE_SEVERITIES },
      valueFormatter: (v) => STATE_LABELS[v as CategoryRow['state']] ?? String(v),
    },
    rowActionsColumn<CategoryRow>([
      {
        icon: 'pi pi-pencil',
        text: 'Rename',
        label: (row) => `Rename the category ${row.name}`,
        onAction: (row) => this.openRename(row),
      },
      {
        icon: (row) => (row.is_active ? 'pi pi-ban' : 'pi pi-check'),
        text: (row) => (row.is_active ? 'Switch off' : 'Switch on'),
        label: (row) => `${row.is_active ? 'Switch off' : 'Switch on'} the category ${row.name}`,
        severity: (row) => (row.is_active ? 'danger' : 'primary'),
        onAction: (row) => this.toggle(row),
      },
    ]),
  ];

  ngOnInit(): void {
    this.reload();
  }

  protected reload(): void {
    this.loading.set(true);
    this.loadError.set(null);
    this.service.listCategories().subscribe({
      next: (list) => {
        this.categories.set(list);
        this.loading.set(false);
      },
      error: (error: unknown) => {
        this.loadError.set(errorMessageFor(error));
        this.loading.set(false);
      },
    });
  }

  protected openAdd(): void {
    this.editing.set(null);
    this.form.reset({ name: '' });
    this.dialogOpen.set(true);
  }

  protected openRename(category: ExpenseCategoryResponse): void {
    this.editing.set(category);
    this.form.reset({ name: category.name });
    this.dialogOpen.set(true);
  }

  protected submit(): void {
    if (this.busy()) return;
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const name = this.form.getRawValue().name.trim();
    const existing = this.editing();
    this.busy.set(true);
    (existing
      ? this.service.updateCategory(existing.id, { name, isActive: existing.is_active })
      : this.service.createCategory(name)
    ).subscribe({
      next: () => {
        this.busy.set(false);
        this.dialogOpen.set(false);
        this.notify.success(existing ? 'Category renamed.' : 'Category added.');
        this.reload();
      },
      error: () => this.busy.set(false),
    });
  }

  /** Switching off is reversible, so it asks nothing: the row's chip changes at once. */
  protected toggle(category: ExpenseCategoryResponse): void {
    const isActive = !category.is_active;
    this.service.updateCategory(category.id, { name: category.name, isActive }).subscribe({
      next: () => {
        this.notify.success(
          isActive ? `${category.name} switched on.` : `${category.name} switched off.`,
        );
        this.reload();
      },
    });
  }
}
