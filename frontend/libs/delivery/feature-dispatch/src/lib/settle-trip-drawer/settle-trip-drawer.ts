import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  input,
  model,
  output,
  signal,
  untracked,
} from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { forkJoin } from 'rxjs';
import { ButtonDirective } from 'primeng/button';
import { Drawer } from 'primeng/drawer';
import { InputText } from 'primeng/inputtext';
import { Message } from 'primeng/message';
import { Tag } from 'primeng/tag';
import { DrawerA11yDirective, SectionCardComponent } from '@lpg/shared/ui';
import {
  AuthService,
  DeliveryService,
  InventoryService,
  errorMessageFor,
  toAppError,
  type ReconciliationRecordCreateRequest,
  type ReconciliationRecordResponse,
  type RouteResponse,
} from '@lpg/shared/data-access';

/** One thing to count on the van: a cylinder type in one status. */
export interface CountRow {
  cylinderTypeId: string;
  status: string;
  name: string;
  recorded: number;
  actual: number;
}

type CountStatus = ReconciliationRecordCreateRequest['status'];
const COUNT_STATUSES: readonly string[] = [
  'filled',
  'empty',
  'damaged',
  'leakage',
  'quarantine',
  'repair',
  'scrap',
];

export type SettleStep = 'count' | 'approve' | 'settle';

const STATUS_WORDS: Record<string, string> = {
  filled: 'Filled',
  empty: 'Empty',
  defective: 'Defective',
};

export function statusWord(status: string): string {
  return (
    STATUS_WORDS[status] ?? status.charAt(0).toUpperCase() + status.slice(1).replaceAll('_', ' ')
  );
}

/** The India calendar day (UTC+5:30) of a timestamp, as `YYYY-MM-DD`. */
function indiaDay(timestamp: string): string {
  return new Date(new Date(timestamp).getTime() + 330 * 60_000).toISOString().slice(0, 10);
}

/**
 * Settling a trip that is back needs the van's stock counted and the count
 * approved by someone else (BR-14, D-16). This walks staff through it in
 * three steps so they never have to know where Inventory keeps it: count what
 * is on the van, get the count approved, settle the trip.
 */
@Component({
  selector: 'lpg-settle-trip-drawer',
  standalone: true,
  imports: [
    FormsModule,
    ButtonDirective,
    Drawer,
    DrawerA11yDirective,
    InputText,
    Message,
    SectionCardComponent,
    Tag,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './settle-trip-drawer.html',
  styleUrl: './settle-trip-drawer.css',
})
export class SettleTripDrawer {
  private readonly inventory = inject(InventoryService);
  private readonly delivery = inject(DeliveryService);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);

  readonly visible = model(false);
  readonly route = input.required<RouteResponse | null>();
  /** Cylinder type names by id, as the board already has them. */
  readonly cylinderNames = input.required<ReadonlyMap<string, string>>();

  readonly settled = output<RouteResponse>();

  protected readonly loading = signal(false);
  protected readonly working = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly rows = signal<CountRow[]>([]);
  protected readonly records = signal<ReconciliationRecordResponse[]>([]);

  private readonly principal = computed(() => this.auth.principal());
  protected readonly canCount = computed(
    () => this.principal()?.permissions.has('inventory:load') ?? false,
  );
  protected readonly canApprove = computed(
    () => this.principal()?.permissions.has('reconciliation:approve') ?? false,
  );

  protected readonly pending = computed(() => this.records().filter((r) => r.state === 'pending'));
  /**
   * The server settles on the van's latest count being approved *and* not
   * older than the trip (BR-14: a daily count). Counted that evening and
   * settled next morning is fine; an approval from before the trip is not.
   */
  protected readonly approvedCount = computed(() => {
    const latest = this.records()[0];
    if (latest?.state !== 'approved') return null;
    const tripDay = this.route()?.date;
    if (!tripDay || !latest.recorded_at) return null;
    return indiaDay(latest.recorded_at) >= indiaDay(tripDay) ? latest : null;
  });

  protected readonly step = computed<SettleStep>(() => {
    if (this.pending().length > 0) return 'approve';
    return this.approvedCount() ? 'settle' : 'count';
  });

  protected readonly title = computed(() => {
    const number = this.route()?.plan?.number;
    return number ? `Settle ${number}` : 'Settle this trip';
  });

  /** Counts the signed-in person made cannot be approved by them. */
  protected mine(record: ReconciliationRecordResponse): boolean {
    return record.recorded_by === this.principal()?.userId;
  }
  protected readonly canApproveAny = computed(
    () => this.canApprove() && this.pending().some((r) => !this.mine(r)),
  );
  protected readonly waitingOnSomeoneElse = computed(
    () => this.pending().length > 0 && !this.canApproveAny(),
  );

  protected statusWord = statusWord;
  protected typeName(id: string): string {
    return this.cylinderNames().get(id) ?? 'Cylinder';
  }
  protected readonly differs = computed(() => this.rows().some((r) => r.actual !== r.recorded));

  constructor() {
    // Reads the van afresh each time it opens, and only then: a refresh of the
    // trip behind it must not wipe what the user is looking at.
    effect(() => {
      if (this.visible()) untracked(() => this.load());
    });
  }

  private load(): void {
    const route = this.route();
    if (!route) return;
    this.error.set(null);
    this.loading.set(true);
    forkJoin({
      balance: this.inventory.getBalance('vehicle', route.vehicle_id),
      records: this.inventory.listReconciliationRecords('vehicle', route.vehicle_id),
    }).subscribe({
      next: ({ balance, records }) => {
        this.records.set(records);
        this.rows.set(this.buildRows(route, balance.balances));
        this.loading.set(false);
      },
      error: (error: unknown) => this.fail(error, true),
    });
  }

  /** What the books show on the van, plus a filled row for any type the trip loaded that has none. */
  private buildRows(
    route: RouteResponse,
    lines: { cylinder_type_id: string; status: string; quantity: number }[],
  ): CountRow[] {
    const rows: CountRow[] = lines
      .filter((l) => COUNT_STATUSES.includes(l.status))
      .map((l) => ({
        cylinderTypeId: l.cylinder_type_id,
        status: l.status,
        name: this.typeName(l.cylinder_type_id),
        recorded: l.quantity,
        actual: l.quantity,
      }));
    for (const loaded of route.loaded_lines ?? []) {
      const has = rows.some(
        (r) => r.cylinderTypeId === loaded.cylinder_type_id && r.status === 'filled',
      );
      if (!has) {
        rows.push({
          cylinderTypeId: loaded.cylinder_type_id,
          status: 'filled',
          name: this.typeName(loaded.cylinder_type_id),
          recorded: 0,
          actual: 0,
        });
      }
    }
    return rows;
  }

  protected setActual(row: CountRow, value: number | null): void {
    this.rows.update((all) =>
      all.map((r) => (r === row ? { ...r, actual: Math.max(0, Math.floor(value ?? 0)) || 0 } : r)),
    );
  }

  protected submitCount(): void {
    const route = this.route();
    if (!route || this.rows().length === 0 || this.working()) return;
    this.working.set(true);
    this.error.set(null);
    forkJoin(
      this.rows().map((r) =>
        this.inventory.createReconciliationRecord('vehicle', route.vehicle_id, {
          cylinder_type_id: r.cylinderTypeId,
          status: r.status as CountStatus,
          actual_quantity: r.actual,
        }),
      ),
    ).subscribe({
      next: () => {
        this.working.set(false);
        this.load();
      },
      error: (error: unknown) => this.fail(error),
    });
  }

  protected approveAll(): void {
    const mine = this.pending().filter((r) => !this.mine(r));
    if (mine.length === 0 || this.working()) return;
    this.working.set(true);
    this.error.set(null);
    forkJoin(mine.map((r) => this.inventory.approveReconciliationRecord(r.id))).subscribe({
      next: () => {
        this.working.set(false);
        this.load();
      },
      error: (error: unknown) => this.fail(error),
    });
  }

  protected settle(): void {
    const route = this.route();
    if (!route || this.working()) return;
    this.working.set(true);
    this.error.set(null);
    this.delivery.completeRouteReconciliation(route.id).subscribe({
      next: (settled) => {
        this.working.set(false);
        this.visible.set(false);
        this.settled.emit(settled);
      },
      error: (error: unknown) => this.fail(error),
    });
  }

  /** Where a count is rejected or the full history seen. */
  protected openInventory(): void {
    const route = this.route();
    this.visible.set(false);
    void this.router.navigate(['/inventory'], {
      queryParams: route ? { type: 'vehicle', id: route.vehicle_id } : {},
    });
  }

  private fail(error: unknown, loadFailed = false): void {
    this.working.set(false);
    if (loadFailed) this.loading.set(false);
    this.error.set(errorMessageFor(error instanceof HttpErrorResponse ? toAppError(error) : error));
  }
}
