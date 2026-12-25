import { Route } from '@angular/router';
import { ExpenseCategoriesPage } from './expense-categories-page';
import { ExpensesPage } from './expenses-page';

/** Mounted at `/expenses` by the dashboard app. */
export const expensesFeatureRoutes: Route[] = [{ path: '', component: ExpensesPage }];

/** Mounted at `/settings/expense-categories` by the dashboard app. */
export const expenseCategoriesRoutes: Route[] = [
  { path: '', component: ExpenseCategoriesPage, title: 'Expense categories' },
];
