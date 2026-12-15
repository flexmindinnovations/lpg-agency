import { Route } from '@angular/router';
export const deliveryDispatchRoutes: Route[] = [
  {
    path: '',
    loadComponent: () =>
      import('./feature-dispatch/feature-dispatch').then((m) => m.FeatureDispatch),
  },
];

/**
 * Master routes (ADR-084): the roads the agency drives again and again. A module
 * of its own, apart from Dispatch, so it has its own path and its own guards.
 */
export const deliveryMasterRoutes: Route[] = [
  {
    path: '',
    loadComponent: () =>
      import('./master-routes/master-routes-page').then((m) => m.MasterRoutesPage),
  },
];
