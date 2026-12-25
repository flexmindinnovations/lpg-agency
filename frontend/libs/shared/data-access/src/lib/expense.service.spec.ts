import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ExpenseService } from './expense.service';
import { ApiConfiguration } from './generated/api-configuration';
import type { ExpenseRequest } from './generated/models/expense-request';

describe('ExpenseService', () => {
  let service: ExpenseService;
  let http: HttpTestingController;

  const body: ExpenseRequest = {
    expense_date: '2026-12-20',
    category_id: 'c-1',
    amount: '1250.00',
    mode: 'cash',
    paid_to: 'Sharma Petrol Pump',
  };
  const expense = { id: 'e-1', category_name: 'Fuel', amount: '1250.00', is_voided: false };

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'https://api.test' } },
      ],
    });
    service = TestBed.inject(ExpenseService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('lists a page of expenses and returns the whole page', () => {
    let received: unknown;
    service.listExpenses({ skip: 50, limit: 50 }).subscribe((page) => (received = page));

    const req = http.expectOne('https://api.test/api/v1/expenses?skip=50&limit=50');
    expect(req.request.method).toBe('GET');
    const page = { items: [], total: 120, skip: 50, limit: 50 };
    req.flush(page);

    expect(received).toEqual(page);
  });

  it('sends only the filters that are set, under the names the server uses', () => {
    service
      .listExpenses({
        search: 'diesel',
        categoryId: 'c-1',
        vehicleId: 'v-1',
        mode: 'upi',
        dateFrom: '2026-12-01',
        dateTo: '2026-12-31',
        includeVoided: false,
      })
      .subscribe();

    const req = http.expectOne((r) => r.url === 'https://api.test/api/v1/expenses');
    expect(req.request.params.get('search')).toBe('diesel');
    expect(req.request.params.get('category_id')).toBe('c-1');
    expect(req.request.params.get('vehicle_id')).toBe('v-1');
    expect(req.request.params.get('mode')).toBe('upi');
    expect(req.request.params.get('date_from')).toBe('2026-12-01');
    expect(req.request.params.get('date_to')).toBe('2026-12-31');
    expect(req.request.params.get('include_voided')).toBe('false');
    req.flush({ items: [], total: 0, skip: 0, limit: 50 });
  });

  it('leaves out blank filters, and asks for voided expenses by not mentioning them', () => {
    service
      .listExpenses({ search: '', categoryId: null, mode: null, includeVoided: true })
      .subscribe();

    const req = http.expectOne('https://api.test/api/v1/expenses');
    expect(req.request.params.keys()).toEqual([]);
    req.flush({ items: [], total: 0, skip: 0, limit: 50 });
  });

  it('reads the summary for a period', () => {
    let received: unknown;
    service.summary('2026-12-01', '2026-12-31').subscribe((s) => (received = s));

    const req = http.expectOne(
      'https://api.test/api/v1/expenses/summary?date_from=2026-12-01&date_to=2026-12-31',
    );
    expect(req.request.method).toBe('GET');
    req.flush({ total: '19900.00' });

    expect(received).toEqual({ total: '19900.00' });
  });

  it('reads one expense by its id', () => {
    let received: unknown;
    service.getExpense('e-1').subscribe((e) => (received = e));

    const req = http.expectOne('https://api.test/api/v1/expenses/e-1');
    expect(req.request.method).toBe('GET');
    req.flush(expense);

    expect(received).toEqual(expense);
  });

  it('records an expense and returns it', () => {
    let received: unknown;
    service.recordExpense(body).subscribe((e) => (received = e));

    const req = http.expectOne('https://api.test/api/v1/expenses');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual(body);
    req.flush(expense);

    expect(received).toEqual(expense);
  });

  it('replaces an expense under its id', () => {
    service.updateExpense('e-1', body).subscribe();

    const req = http.expectOne('https://api.test/api/v1/expenses/e-1');
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toEqual(body);
    req.flush(expense);
  });

  it('voids an expense with its reason', () => {
    let received: unknown;
    service.voidExpense('e-1', 'Entered twice').subscribe((e) => (received = e));

    const req = http.expectOne('https://api.test/api/v1/expenses/e-1/void');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ reason: 'Entered twice' });
    req.flush({ ...expense, is_voided: true });

    expect(received).toEqual({ ...expense, is_voided: true });
  });
});
