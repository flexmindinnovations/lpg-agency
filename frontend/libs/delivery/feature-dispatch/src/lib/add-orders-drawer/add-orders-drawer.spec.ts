import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ApiConfiguration } from '@lpg/shared/data-access';
import { AddOrdersDrawer, type OrderChoice, type RouteChoice } from './add-orders-drawer';

const API = 'http://test/api/v1/routes';

const routes: RouteChoice[] = [
  { id: 'r1', label: 'RT-01 · Kondapur → Gachibowli', branchId: 'b1' },
  { id: 'r2', label: 'RT-02 · Secunderabad → Uppal', branchId: 'b2' },
];

function order(id: string, branchId: string): OrderChoice {
  return {
    id,
    branchId,
    addressId: `addr-${id}`,
    number: `ORD-${id}`,
    customer: `Customer ${id}`,
    address: 'Somewhere',
    cylinders: '1 × 14.2 kg',
    day: 'Dec 15, 2026',
    requestedDate: '2026-12-15',
  };
}

const orders = [order('o1', 'b1'), order('o2', 'b1'), order('o3', 'b2')];

type Internals = {
  routeId: { (): string | null; set: (id: string | null) => void };
  routeChoices: () => RouteChoice[];
  candidates: () => OrderChoice[];
  pickedCount: () => number;
  allPicked: () => boolean;
  saving: () => boolean;
  error: () => string | null;
  emptyHint: () => string;
  toggle: (id: string, checked: boolean) => void;
  toggleAll: (checked: boolean) => void;
  save: () => void;
};

describe('AddOrdersDrawer', () => {
  function open(preset: { routeId?: string; orderId?: string } = {}, list = orders) {
    TestBed.configureTestingModule({
      imports: [AddOrdersDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
      ],
    });
    const fixture = TestBed.createComponent(AddOrdersDrawer);
    fixture.componentRef.setInput('routes', routes);
    fixture.componentRef.setInput('orders', list);
    fixture.componentRef.setInput('presetRouteId', preset.routeId ?? null);
    fixture.componentRef.setInput('presetOrderId', preset.orderId ?? null);
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    const added: number[] = [];
    fixture.componentInstance.added.subscribe((count) => added.push(count));
    return {
      fixture,
      added,
      component: fixture.componentInstance as unknown as Internals,
      http: TestBed.inject(HttpTestingController),
    };
  }

  it('opened from a trip, starts on that route and lists only its branch’s orders', () => {
    const { component } = open({ routeId: 'r1' });

    expect(component.routeId()).toBe('r1');
    expect(component.candidates().map((o) => o.id)).toEqual(['o1', 'o2']);
    expect(component.pickedCount()).toBe(0);
  });

  it('opened from an order, ticks it and offers only routes of its branch', () => {
    const { component } = open({ orderId: 'o3' });

    expect(component.routeChoices().map((r) => r.id)).toEqual(['r2']);
    // One route fits, so it is chosen for the admin.
    expect(component.routeId()).toBe('r2');
    expect(component.pickedCount()).toBe(1);
  });

  it('asks to choose a route when several fit', () => {
    const { component } = open({ orderId: 'o1' }, [order('o1', 'b1')]);
    component.routeId.set(null);

    expect(component.candidates()).toEqual([]);
    expect(component.emptyHint()).toBe('Choose a route to see the orders that can join it.');
  });

  it('selects all and none', () => {
    const { component } = open({ routeId: 'r1' });

    component.toggleAll(true);
    expect(component.allPicked()).toBe(true);
    expect(component.pickedCount()).toBe(2);

    component.toggleAll(false);
    expect(component.pickedCount()).toBe(0);
  });

  it('drops a ticked order that is no longer in the list when the route changes', () => {
    const { component } = open({ routeId: 'r1' });
    component.toggle('o1', true);

    component.routeId.set('r2');

    expect(component.pickedCount()).toBe(0);
  });

  it('adds the ticked orders to the route one after another, then closes and reports the count', () => {
    const { fixture, component, http, added } = open({ routeId: 'r1' });
    component.toggleAll(true);

    component.save();
    const first = http.expectOne(`${API}/r1/assign-order`);
    expect(first.request.method).toBe('POST');
    expect(first.request.body).toEqual({ order_id: 'o1' });
    // The second is not sent until the first is done.
    http.expectNone(`${API}/r1/assign-order`);
    first.flush({});
    const second = http.expectOne(`${API}/r1/assign-order`);
    expect(second.request.body).toEqual({ order_id: 'o2' });
    second.flush({});

    expect(added).toEqual([2]);
    expect(fixture.componentInstance.visible()).toBe(false);
    expect(component.saving()).toBe(false);
  });

  it('stops at the first order the server refuses and keeps the ones already added', () => {
    const { fixture, component, http, added } = open({ routeId: 'r1' });
    component.toggleAll(true);

    component.save();
    http.expectOne(`${API}/r1/assign-order`).flush({});
    http
      .expectOne(`${API}/r1/assign-order`)
      .flush(
        { title: 'Order already on a route', detail: 'Order ORD-o2 is already assigned.' },
        { status: 409, statusText: 'Conflict' },
      );

    expect(added).toEqual([1]);
    expect(component.error()).toContain('1 added, then it stopped');
    expect(fixture.componentInstance.visible()).toBe(true);
    expect(component.saving()).toBe(false);
  });

  it('sends nothing without a route or an order', () => {
    const { component, http } = open();

    component.save();

    http.expectNone(`${API}/r1/assign-order`);
    expect(component.saving()).toBe(false);
  });
});
