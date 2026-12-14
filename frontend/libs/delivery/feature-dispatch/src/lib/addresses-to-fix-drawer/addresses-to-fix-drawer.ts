import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  model,
  output,
  signal,
} from '@angular/core';
import { Router } from '@angular/router';
import { Drawer } from 'primeng/drawer';
import { Message } from 'primeng/message';
import { DrawerA11yDirective, SectionCardComponent, StatusChipCell } from '@lpg/shared/ui';
import { DataGridComponent, type DataGridColumn } from '@lpg/shared/ui/data-grid';
import {
  DeliveryService,
  errorMessageFor,
  type AddressNeedingLocationResponse,
} from '@lpg/shared/data-access';

/** What is missing from an address, in the words the office uses. */
export const ADDRESS_ISSUE_LABELS: Record<string, string> = {
  no_pin: 'No map pin',
  no_pincode: 'No pincode',
  no_pin_or_pincode: 'No pin or pincode',
};

export interface AddressToFix extends AddressNeedingLocationResponse {
  readonly issue: string;
  readonly address_text: string;
}

/** `missing` is a list of `pin` and `pincode`; the grid shows one state. */
export function issueOf(missing: readonly string[]): string {
  const pin = missing.includes('pin');
  const pincode = missing.includes('pincode');
  if (pin && pincode) return 'no_pin_or_pincode';
  return pincode ? 'no_pincode' : 'no_pin';
}

function addressText(address: AddressNeedingLocationResponse): string {
  return [address.line_1, address.area, address.city, address.pincode]
    .filter((part) => !!part)
    .join(', ');
}

/**
 * Delivery addresses no route can reach, because they have no map pin or no
 * pincode. Saving an address looks its pin up by itself; what is listed here is
 * what that could not do, or addresses saved before routes existed. Nothing is
 * blocked: such orders simply wait in the Unrouted column.
 */
@Component({
  selector: 'lpg-addresses-to-fix-drawer',
  standalone: true,
  imports: [Drawer, DrawerA11yDirective, Message, SectionCardComponent, DataGridComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './addresses-to-fix-drawer.html',
  styleUrl: './addresses-to-fix-drawer.css',
})
export class AddressesToFixDrawer {
  private readonly delivery = inject(DeliveryService);
  private readonly router = inject(Router);

  readonly visible = model(false);
  /** How many addresses are waiting, so the board's button can say so. */
  readonly counted = output<number>();

  protected readonly rows = signal<AddressToFix[]>([]);
  protected readonly total = signal(0);
  protected readonly loading = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly more = computed(() => Math.max(this.total() - this.rows().length, 0));

  protected readonly columns: DataGridColumn<AddressToFix>[] = [
    {
      field: 'customer_name',
      header: 'Customer',
      flex: 1.2,
      sortable: true,
      onLinkClick: (row) => this.openCustomer(row),
    },
    { field: 'phone_number', header: 'Phone', width: 140 },
    { field: 'address_text', header: 'Address', flex: 2 },
    {
      field: 'issue',
      header: 'Missing',
      width: 170,
      sortable: true,
      cellRenderer: StatusChipCell,
      cellRendererParams: {
        labelMap: ADDRESS_ISSUE_LABELS,
        severityMap: { no_pin: 'warn', no_pincode: 'warn', no_pin_or_pincode: 'danger' },
      },
    },
  ];

  constructor() {
    // Built when the drawer opens, so the list is fresh each time.
    effect(() => {
      if (this.visible()) this.load();
    });
  }

  /** Loads the first page; also called by the board to show the count. */
  load(): void {
    this.loading.set(true);
    this.error.set(null);
    this.delivery.listAddressesNeedingLocation(0, 200).subscribe({
      next: (page) => {
        this.rows.set(
          page.items.map((item) => ({
            ...item,
            issue: issueOf(item.missing),
            address_text: addressText(item),
          })),
        );
        this.total.set(page.total);
        this.counted.emit(page.total);
        this.loading.set(false);
      },
      error: (error: unknown) => {
        this.error.set(errorMessageFor(error));
        this.loading.set(false);
      },
    });
  }

  private openCustomer(row: AddressToFix): void {
    this.visible.set(false);
    void this.router.navigate(['/customers'], { queryParams: { id: row.customer_id } });
  }
}
