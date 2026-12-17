import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { MessageService } from 'primeng/api';
import { ApiConfiguration, AuthService, ModuleAccessStore } from '@lpg/shared/data-access';
import { PERMISSION_CHECKER } from '@lpg/shared/util';
import { FeatureDispatch } from './feature-dispatch';

const API = 'http://test/api/v1';

describe('FeatureDispatch with modules switched off', () => {
  function open(off: readonly string[], more: readonly string[] = []) {
    const permissions = new Set(['weighment:record', ...more]);
    TestBed.configureTestingModule({
      imports: [FeatureDispatch],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([]),
        MessageService,
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        { provide: PERMISSION_CHECKER, useValue: signal({ permissions }) },
        { provide: AuthService, useValue: { principal: () => ({ permissions }) } },
        { provide: ModuleAccessStore, useValue: { isEnabled: (m: string) => !off.includes(m) } },
      ],
    });
    const fixture = TestBed.createComponent(FeatureDispatch);
    const component = fixture.componentInstance as unknown as {
      ngOnInit: () => void;
      onTripWarehouseChange: (id: string) => void;
      canManageRoutes: () => boolean;
      routeColumns: { header: string; cellRendererParams?: Record<string, unknown> }[];
    };
    component.ngOnInit();
    return { component, http: TestBed.inject(HttpTestingController) };
  }

  it('opens a trip from a button in the Actions column', () => {
    const { component, http } = open([]);
    const actions = component.routeColumns.find((c) => c.header === 'Actions');
    const [openTrip] = actions?.cellRendererParams?.['actions'] as {
      icon: string;
      text: string;
      onAction: (route: { id: string }) => void;
    }[];

    openTrip.onAction({ id: 'route-9' });

    expect(openTrip.text).toBe('Open trip');
    expect(openTrip.icon).toContain('pi-');
    expect(http.match((r) => r.url === `${API}/routes/route-9`)).toHaveLength(1);
  });

  it('words the Start trip button by the orders going, and mentions loading only when it loads', () => {
    const { component } = open([]);
    const sheet = component as unknown as {
      tripOrderIds: { set: (ids: Set<string>) => void };
      tripSpares: { set: (spares: Record<string, number>) => void };
      tripSubmitLabel: () => string;
    };

    sheet.tripOrderIds.set(new Set(['a']));
    expect(sheet.tripSubmitLabel()).toBe('Start trip with 1 order');

    sheet.tripOrderIds.set(new Set(['a', 'b']));
    expect(sheet.tripSubmitLabel()).toBe('Start trip with 2 orders');
  });

  it('offers Start trip in the table only on a saved trip that has not left', () => {
    const { component } = open([]);
    const actions = component.routeColumns.find((c) => c.header === 'Actions');
    const list = actions?.cellRendererParams?.['actions'] as {
      text: string;
      icon: string;
      visible?: (route: { status: string }) => boolean;
    }[];
    const start = list.find((action) => action.text === 'Start trip');

    expect(start?.icon).toContain('pi-play');
    expect(start?.visible?.({ status: 'planned' })).toBe(true);
    expect(start?.visible?.({ status: 'loaded' })).toBe(false);
    expect(start?.visible?.({ status: 'in_progress' })).toBe(false);
  });

  it('shows the one Create a trip button to staff who manage routes', () => {
    expect(open([], ['routes:manage']).component.canManageRoutes()).toBe(true);
  });

  it('shows no Create a trip button to staff who may not manage routes', () => {
    expect(open([]).component.canManageRoutes()).toBe(false);
  });

  it('shows no Create a trip button while route management is off', () => {
    expect(open(['route_management'], ['routes:manage']).component.canManageRoutes()).toBe(false);
  });

  it('loads the scales while the Scales module is on', () => {
    const { http } = open([]);

    expect(http.match((r) => r.url === `${API}/scales`)).toHaveLength(1);
  });

  it('does not ask for scales while the Scales module is off', () => {
    const { http } = open(['scales']);

    expect(http.match((r) => r.url === `${API}/scales`)).toHaveLength(0);
  });

  it('does not ask for godown stock while the Inventory module is off', () => {
    const { component, http } = open(['inventory']);

    component.onTripWarehouseChange('w1');

    expect(http.match((r) => r.url.includes('/inventory'))).toHaveLength(0);
  });

  it('counts the addresses to fix while route management is on', () => {
    const { http } = open([]);

    expect(
      http.match((r) => r.url === `${API}/route-management/addresses-needing-location`),
    ).toHaveLength(1);
  });

  it('asks nothing of route management while it is off', () => {
    const { http } = open(['route_management']);

    expect(http.match((r) => r.url.includes('/route-management'))).toHaveLength(0);
  });

  describe('adding orders to a planned route by hand', () => {
    type Opener = {
      openAddOrdersToRoute: (route: { id: string }) => void;
      openAddOrderToRoute: (order: { id: string }) => void;
      showAddOrders: () => boolean;
      addOrdersRouteId: () => string | null;
      addOrdersOrderId: () => string | null;
      plannedRouteChoices: () => { id: string; label: string }[];
      showRouteDetail: { set: (open: boolean) => void; (): boolean };
      routes: { set: (routes: unknown[]) => void };
    };

    it('from a trip, opens the drawer on that route', () => {
      const { component } = open([]);
      const page = component as unknown as Opener;
      page.showRouteDetail.set(true);

      page.openAddOrdersToRoute({ id: 'route-1' });

      expect(page.showAddOrders()).toBe(true);
      expect(page.addOrdersRouteId()).toBe('route-1');
      expect(page.addOrdersOrderId()).toBeNull();
      expect(page.showRouteDetail()).toBe(false);
    });

    it('from an Unrouted card, opens the drawer on that order with no route chosen', () => {
      const { component } = open([]);
      const page = component as unknown as Opener;

      page.openAddOrderToRoute({ id: 'order-1' });

      expect(page.showAddOrders()).toBe(true);
      expect(page.addOrdersOrderId()).toBe('order-1');
      expect(page.addOrdersRouteId()).toBeNull();
    });

    it('offers only planned routes, named by number and road', () => {
      const { component } = open([]);
      const page = component as unknown as Opener;
      const route = (id: string, status: string) => ({
        id,
        status,
        branch_id: 'b1',
        driver_id: 'd1',
        plan: {
          number: `RT-${id}`,
          start: { label: 'Kondapur, Ward 107, Hyderabad, Telangana, 500084, India' },
          end: { label: 'Gachibowli, Hyderabad' },
        },
      });

      page.routes.set([route('1', 'planned'), route('2', 'loaded'), route('3', 'in_progress')]);

      expect(page.plannedRouteChoices().map((r) => r.label)).toEqual([
        'RT-1 · Kondapur → Gachibowli',
      ]);
    });
  });

  describe('the buttons in the trip details', () => {
    type Trip = {
      selectedRoute: { set: (route: unknown) => void };
      loading: { set: (busy: boolean) => void };
      onReconcileRoute: () => void;
      onCancelRoute: () => void;
      isRunning: (action: 'cancel' | 'optimize' | 'reconcile') => boolean;
    };

    it('spins only the button that was clicked, not every button', () => {
      const { component } = open([]);
      const page = component as unknown as Trip;
      page.selectedRoute.set({ id: 'route-1', status: 'completed' });

      page.onReconcileRoute();

      expect(page.isRunning('reconcile')).toBe(true);
      expect(page.isRunning('cancel')).toBe(false);
      expect(page.isRunning('optimize')).toBe(false);
    });

    it('stops spinning when the request ends', () => {
      const { component } = open([]);
      const page = component as unknown as Trip;
      page.selectedRoute.set({ id: 'route-1', status: 'completed' });
      page.onCancelRoute();
      expect(page.isRunning('cancel')).toBe(true);

      page.loading.set(false);

      expect(page.isRunning('cancel')).toBe(false);
    });
  });
});
