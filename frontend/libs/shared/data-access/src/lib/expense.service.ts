import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiConfiguration } from './generated/api-configuration';
import { expenseSummaryApiV1ExpensesSummaryGet } from './generated/fn/expenses/expense-summary-api-v-1-expenses-summary-get';
import { getExpenseApiV1ExpensesExpenseIdGet } from './generated/fn/expenses/get-expense-api-v-1-expenses-expense-id-get';
import { listExpensesApiV1ExpensesGet } from './generated/fn/expenses/list-expenses-api-v-1-expenses-get';
import { recordExpenseApiV1ExpensesPost } from './generated/fn/expenses/record-expense-api-v-1-expenses-post';
import { updateExpenseApiV1ExpensesExpenseIdPut } from './generated/fn/expenses/update-expense-api-v-1-expenses-expense-id-put';
import { uploadBillApiV1ExpensesBillsPost } from './generated/fn/expenses/upload-bill-api-v-1-expenses-bills-post';
import { voidExpenseApiV1ExpensesExpenseIdVoidPost } from './generated/fn/expenses/void-expense-api-v-1-expenses-expense-id-void-post';
import type { ExpenseBillResponse } from './generated/models/expense-bill-response';
import type { ExpenseRequest } from './generated/models/expense-request';
import type { ExpenseResponse } from './generated/models/expense-response';
import type { ExpenseSummaryResponse } from './generated/models/expense-summary-response';
import type { LedgerPageResponse } from './generated/models/ledger-page-response';

/** What the expenses list can be narrowed by; each is optional. */
export interface ExpenseFilters {
  skip?: number;
  limit?: number;
  search?: string | null;
  categoryId?: string | null;
  vehicleId?: string | null;
  mode?: 'cash' | 'bank_transfer' | 'upi' | 'cheque' | null;
  dateFrom?: string | null;
  dateTo?: string | null;
  /** Voided expenses are listed (struck through) unless this is `false`. */
  includeVoided?: boolean;
}

/**
 * Expenses (feature 87): what the agency spends that is not a vendor bill. Thin
 * wrapper over the generated `/expenses` client. The list also carries each
 * payment made to a vendor (`source: 'vendor_payment'`) while Purchases is on;
 * those rows are changed on the vendor bill, never here.
 */
@Injectable({ providedIn: 'root' })
export class ExpenseService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ApiConfiguration);

  listExpenses(filters: ExpenseFilters = {}): Observable<LedgerPageResponse> {
    return listExpensesApiV1ExpensesGet(this.http, this.config.rootUrl, {
      skip: filters.skip,
      limit: filters.limit,
      search: filters.search || undefined,
      category_id: filters.categoryId || undefined,
      vehicle_id: filters.vehicleId || undefined,
      mode: filters.mode || undefined,
      date_from: filters.dateFrom || undefined,
      date_to: filters.dateTo || undefined,
      include_voided: filters.includeVoided === false ? false : undefined,
    }).pipe(map((response) => response.body));
  }

  /** Store the photo or scan of a bill; send the returned `bill_ref` with the expense. */
  uploadBill(file: File): Observable<ExpenseBillResponse> {
    return uploadBillApiV1ExpensesBillsPost(this.http, this.config.rootUrl, {
      body: { file },
    }).pipe(map((response) => response.body));
  }

  /** What was spent in a period (at most 366 days), by category and by vehicle. */
  summary(dateFrom: string, dateTo: string): Observable<ExpenseSummaryResponse> {
    return expenseSummaryApiV1ExpensesSummaryGet(this.http, this.config.rootUrl, {
      date_from: dateFrom,
      date_to: dateTo,
    }).pipe(map((response) => response.body));
  }

  getExpense(expenseId: string): Observable<ExpenseResponse> {
    return getExpenseApiV1ExpensesExpenseIdGet(this.http, this.config.rootUrl, {
      expense_id: expenseId,
    }).pipe(map((response) => response.body));
  }

  recordExpense(body: ExpenseRequest): Observable<ExpenseResponse> {
    return recordExpenseApiV1ExpensesPost(this.http, this.config.rootUrl, { body }).pipe(
      map((response) => response.body),
    );
  }

  /** Replaces the expense's contents; a voided expense cannot be changed. */
  updateExpense(expenseId: string, body: ExpenseRequest): Observable<ExpenseResponse> {
    return updateExpenseApiV1ExpensesExpenseIdPut(this.http, this.config.rootUrl, {
      expense_id: expenseId,
      body,
    }).pipe(map((response) => response.body));
  }

  /** An expense is never deleted: a wrong one is voided with a reason (an agency admin). */
  voidExpense(expenseId: string, reason: string): Observable<ExpenseResponse> {
    return voidExpenseApiV1ExpensesExpenseIdVoidPost(this.http, this.config.rootUrl, {
      expense_id: expenseId,
      body: { reason },
    }).pipe(map((response) => response.body));
  }
}
