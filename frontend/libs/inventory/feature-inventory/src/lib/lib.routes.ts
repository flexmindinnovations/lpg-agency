import { Route } from '@angular/router';

export const inventoryFeatureRoutes: Route[] = [
  {
    path: '',
    loadComponent: () =>
      import('./feature-inventory/feature-inventory').then((m) => m.FeatureInventory),
  },
];

/** `/vendors` — the agency's cylinder suppliers (feature 84). */
export const vendorsFeatureRoutes: Route[] = [
  {
    path: '',
    loadComponent: () => import('./vendors-page/vendors-page').then((m) => m.VendorsPage),
  },
];
