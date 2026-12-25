import { Route } from '@angular/router';
import { ExpensesPage } from './expenses-page';

/** Mounted at `/expenses` by the dashboard app. */
export const expensesFeatureRoutes: Route[] = [{ path: '', component: ExpensesPage }];
