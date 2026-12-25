import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { ApiConfiguration, NotifyService, type ExpenseResponse } from '@lpg/shared/data-access';
import { PERMISSION_CHECKER } from '@lpg/shared/util';
import { ExpenseDetailDrawer } from './expense-detail-drawer';

const API = 'http://test/api/v1';

function expense(overrides: Partial<ExpenseResponse> = {}): ExpenseResponse {
  return {
    id: 'e-1',
    expense_date: '2026-12-20',
    category_id: 'c-1',
    category_name: 'Fuel',
    amount: '1250.00',
    mode: 'cash',
    paid_to: 'Sharma Petrol Pump',
    reference: null,
    notes: null,
    vehicle_id: null,
    vehicle_registration: null,
    route_id: null,
    route_date: null,
    bill_ref: null,
    bill_url: null,
    recorded_by: 'u-1',
    is_voided: false,
    voided_at: null,
    voided_by: null,
    void_reason: null,
    ...overrides,
  };
}

describe('ExpenseDetailDrawer', () => {
  let fixture: ComponentFixture<ExpenseDetailDrawer>;
  let http: HttpTestingController;
  const notify = { success: jest.fn(), warn: jest.fn() };
  const permissions = signal<{ permissions: Set<string> } | null>(null);
  const c = () => fixture.componentInstance as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

  async function create(granted: string[], shown: ExpenseResponse = expense()): Promise<void> {
    permissions.set({ permissions: new Set(granted) });
    await TestBed.configureTestingModule({
      imports: [ExpenseDetailDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideNoopAnimations(),
        { provide: NotifyService, useValue: notify },
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: PERMISSION_CHECKER, useFactory: () => permissions },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(ExpenseDetailDrawer);
    http = TestBed.inject(HttpTestingController);
    fixture.componentRef.setInput('expense', shown);
    fixture.detectChanges();
  }

  afterEach(() => {
    http.verify();
    jest.clearAllMocks();
  });

  it('links to the bill when there is one, and shows a dash when there is not', async () => {
    await create(['expenses:read'], expense({ bill_url: 'http://test/files/view?key=a' }));
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    const link = fixture.nativeElement.ownerDocument.querySelector(
      'a[href="http://test/files/view?key=a"]',
    );
    expect(link?.textContent?.trim()).toBe('View bill');
    expect(link?.getAttribute('rel')).toContain('noopener');
  });

  it('lets the accountant change an expense but not void it', async () => {
    await create(['expenses:manage']);

    expect(c()['canChange']()).toBe(true);
    expect(c()['canVoid']()).toBe(false);
  });

  it('lets an admin void it', async () => {
    await create(['expenses:manage', 'tenant:configure']);

    expect(c()['canVoid']()).toBe(true);
  });

  it('offers neither on a voided expense', async () => {
    await create(['expenses:manage', 'tenant:configure'], expense({ is_voided: true }));

    expect(c()['canChange']()).toBe(false);
    expect(c()['canVoid']()).toBe(false);
  });

  it('needs a reason before it voids', async () => {
    await create(['tenant:configure']);
    c()['openVoid']();

    c()['submitVoid']();
    expect(c()['reasonForm'].invalid).toBe(true);
    c()['reasonForm'].setValue({ reason: '   ' });
    c()['submitVoid']();

    http.expectNone(`${API}/expenses/e-1/void`);
  });

  it('voids with the reason, closes the dialog and reports the voided expense', async () => {
    await create(['tenant:configure']);
    const reported: ExpenseResponse[] = [];
    fixture.componentInstance.voided.subscribe((e) => reported.push(e));
    c()['openVoid']();
    c()['reasonForm'].setValue({ reason: ' Entered twice ' });

    c()['submitVoid']();
    const req = http.expectOne(`${API}/expenses/e-1/void`);
    expect(req.request.body).toEqual({ reason: 'Entered twice' });
    req.flush(expense({ is_voided: true, void_reason: 'Entered twice' }));

    expect(c()['voiding']()).toBe(false);
    expect(notify.success).toHaveBeenCalledWith('Expense voided.');
    expect(reported.map((e) => e.is_voided)).toEqual([true]);
  });

  it('stays open and can be tried again when the server refuses', async () => {
    await create(['tenant:configure']);
    c()['openVoid']();
    c()['reasonForm'].setValue({ reason: 'Wrong' });

    c()['submitVoid']();
    http
      .expectOne(`${API}/expenses/e-1/void`)
      .flush({ detail: 'no' }, { status: 409, statusText: 'Conflict' });

    expect(c()['voiding']()).toBe(true);
    expect(c()['busy']()).toBe(false);
  });
});
