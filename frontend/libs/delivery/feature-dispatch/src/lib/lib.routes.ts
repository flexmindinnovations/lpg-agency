import { Route } from '@angular/router';
import { moduleGuard, permissionGuard } from '@lpg/shared/data-access';

export const deliveryDispatchRoutes: Route[] = [
  {
    path: '',
    loadComponent: () =>
      import('./feature-dispatch/feature-dispatch').then((m) => m.FeatureDispatch),
  },
  {
    // Master routes (ADR-084): the roads the agency drives again and again.
    path: 'routes',
    canActivate: [permissionGuard('routes:manage'), moduleGuard('route_management')],
    data: {
      breadcrumbs: [
        { label: 'Dispatch', routerLink: '/dispatch' },
        { label: 'Routes', routerLink: '/dispatch/routes' },
      ],
    },
    loadComponent: () =>
      import('./master-routes/master-routes-page').then((m) => m.MasterRoutesPage),
  },
];
