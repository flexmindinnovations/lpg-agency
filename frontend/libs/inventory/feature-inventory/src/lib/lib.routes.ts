import { Route } from '@angular/router';
import { permissionGuard } from '@lpg/shared/data-access';
import { unsavedChangesGuard } from '@lpg/shared/ui';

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
  // Adding and editing are admin-only pages of steps (feature 86).
  {
    path: 'new',
    canActivate: [permissionGuard('tenant:configure')],
    canDeactivate: [unsavedChangesGuard],
    data: {
      breadcrumbs: [
        { label: 'Vendors', routerLink: '/vendors' },
        { label: 'Add vendor', routerLink: '/vendors/new' },
      ],
    },
    loadComponent: () => import('./vendors-page/vendor-form-page').then((m) => m.VendorFormPage),
  },
  {
    path: ':id/edit',
    canActivate: [permissionGuard('tenant:configure')],
    canDeactivate: [unsavedChangesGuard],
    data: {
      breadcrumbs: [{ label: 'Vendors', routerLink: '/vendors' }, { label: 'Edit vendor' }],
    },
    loadComponent: () => import('./vendors-page/vendor-form-page').then((m) => m.VendorFormPage),
  },
];

/** `/purchases` — the bills vendors send for cylinders (feature 85). */
export const purchasesFeatureRoutes: Route[] = [
  {
    path: '',
    loadComponent: () => import('./purchases-page/purchases-page').then((m) => m.PurchasesPage),
  },
  // Recording and rewriting a bill are pages of steps (feature 86).
  {
    path: 'new',
    canActivate: [permissionGuard('purchases:manage')],
    canDeactivate: [unsavedChangesGuard],
    data: {
      breadcrumbs: [
        { label: 'Purchases', routerLink: '/purchases' },
        { label: 'Record bill', routerLink: '/purchases/new' },
      ],
    },
    loadComponent: () => import('./purchases-page/bill-form-page').then((m) => m.BillFormPage),
  },
  {
    path: ':id/edit',
    canActivate: [permissionGuard('purchases:manage')],
    canDeactivate: [unsavedChangesGuard],
    data: {
      breadcrumbs: [{ label: 'Purchases', routerLink: '/purchases' }, { label: 'Edit bill' }],
    },
    loadComponent: () => import('./purchases-page/bill-form-page').then((m) => m.BillFormPage),
  },
];
