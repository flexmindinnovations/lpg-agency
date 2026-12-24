import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiConfiguration } from './generated/api-configuration';
import { createCategoryApiV1ExpenseCategoriesPost } from './generated/fn/expenses/create-category-api-v-1-expense-categories-post';
import { listCategoriesApiV1ExpenseCategoriesGet } from './generated/fn/expenses/list-categories-api-v-1-expense-categories-get';
import { updateCategoryApiV1ExpenseCategoriesCategoryIdPut } from './generated/fn/expenses/update-category-api-v-1-expense-categories-category-id-put';
import type { ExpenseCategoryResponse } from './generated/models/expense-category-response';

/**
 * Expense categories (feature 87): the agency's own list of what it spends on,
 * started from a standard list. A category is never deleted, only switched off:
 * it is then not offered for new expenses but stays on the old ones.
 */
@Injectable({ providedIn: 'root' })
export class ExpenseCategoryService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ApiConfiguration);

  /** Alphabetical. `activeOnly` leaves out the switched-off ones, for the expense form. */
  listCategories(options: { activeOnly?: boolean } = {}): Observable<ExpenseCategoryResponse[]> {
    return listCategoriesApiV1ExpenseCategoriesGet(this.http, this.config.rootUrl, {
      active_only: options.activeOnly || undefined,
    }).pipe(map((response) => response.body));
  }

  createCategory(name: string): Observable<ExpenseCategoryResponse> {
    return createCategoryApiV1ExpenseCategoriesPost(this.http, this.config.rootUrl, {
      body: { name },
    }).pipe(map((response) => response.body));
  }

  /** Renames a category, or switches it on or off. */
  updateCategory(
    categoryId: string,
    changes: { name: string; isActive: boolean },
  ): Observable<ExpenseCategoryResponse> {
    return updateCategoryApiV1ExpenseCategoriesCategoryIdPut(this.http, this.config.rootUrl, {
      category_id: categoryId,
      body: { name: changes.name, is_active: changes.isActive },
    }).pipe(map((response) => response.body));
  }
}
