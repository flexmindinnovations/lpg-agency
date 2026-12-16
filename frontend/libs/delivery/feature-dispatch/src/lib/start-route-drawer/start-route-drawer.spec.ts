import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ApiConfiguration, type MasterRouteResponse } from '@lpg/shared/data-access';
import { StartRouteDrawer } from './start-route-drawer';

const API = 'http://test/api/v1/route-management/master-routes';

const MEMBERS = [
  {
    address_id: 'a1',
    customer_id: 'c1',
    customer_name: 'SS Gas Agency',
    line_1: '8 Albahar',
    phone_number: '9',
    city: 'Pune',
  },
  {
    address_id: 'a2',
    customer_id: 'c2',
    customer_name: 'Rao Stores',
    line_1: '4 Camp Road',
    phone_number: '9',
  },
  {
    address_id: 'a3',
    customer_id: 'c3',
    customer_name: 'Quiet Cafe',
    line_1: '1 Main St',
    phone_number: '9',
  },
];

function waiting(id: string, addressId: string, requestedDate: string) {
  return {
    id,
    branchId: 'b1',
    addressId,
    number: `ORD-${id}`,
    customer: 'x',
    address: 'y',
    cylinders: '2 × 14.2 kg',
    day: 'x',
    requestedDate,
  };
}

function master(overrides: Partial<MasterRouteResponse> = {}): MasterRouteResponse {
  return {
    id: 'm1',
    name: 'Pune - Lonavala',
    start: { latitude: 18.52, longitude: 73.85, label: 'Pune godown' },
    end: { latitude: 18.75, longitude: 73.4, label: 'Lonavala' },
    cutoff_time: '09:30:00',
    is_active: true,
    ...overrides,
  } as MasterRouteResponse;
}

interface Form {
  masterChoices: () => { id: string; label: string }[];
  masterId: () => string | null;
  driverId: { (): string | null; set: (value: string | null) => void };
  vehicleId: { (): string | null; set: (value: string | null) => void };
  day: { set: (day: Date) => void };
  canSave: () => boolean;
  error: () => string | null;
  onMasterChange: (id: string | null) => void;
  planOneOff: () => void;
  extraChoices: () => { id: string; label: string }[];
  extraOrders: () => { number: string }[];
  addExtra: (orderId: string | null) => void;
  removeExtra: (orderId: string) => void;
  isCollapsed: (addressId: string) => boolean;
  toggle: (addressId: string) => void;
  members: () => unknown[] | null;
  customersWithOrders: () => { customer: string; orders: { number: string }[] }[];
  orderCount: () => number;
  visible: () => boolean;
  save: () => void;
}

describe('StartRouteDrawer', () => {
  function open(masters: MasterRouteResponse[], orders: unknown[] = []) {
    TestBed.configureTestingModule({
      imports: [StartRouteDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
      ],
    });
    const fixture = TestBed.createComponent(StartRouteDrawer);
    fixture.componentRef.setInput('masters', masters);
    fixture.componentRef.setInput('orders', orders);
    fixture.componentRef.setInput('drivers', [
      { id: 'd1', label: 'Ravi', disabled: false },
      { id: 'd2', label: 'Sunil', disabled: false },
    ]);
    fixture.componentRef.setInput('vehicles', [{ id: 'v1', label: 'Tempo', disabled: false }]);
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    const form = fixture.componentInstance as unknown as Form;
    form.day.set(new Date(2026, 11, 16));
    return { fixture, form, http: TestBed.inject(HttpTestingController) };
  }

  it('hands over to the one-off road form, closing itself', () => {
    const { fixture, form } = open([master()]);
    const handedOver = jest.fn();
    fixture.componentInstance.oneOff.subscribe(handedOver);

    form.planOneOff();

    expect(handedOver).toHaveBeenCalledTimes(1);
    expect(form.visible()).toBe(false);
  });

  describe('the customers and orders of the chosen route', () => {
    function openWithOrders(orders: ReturnType<typeof waiting>[]) {
      const opened = open([master()], orders);
      opened.http.expectOne(`${API}/m1`).flush({ master_route: master(), members: MEMBERS });
      opened.fixture.detectChanges();
      return opened;
    }

    it('loads the customers of the route when it is chosen', () => {
      const { form } = openWithOrders([]);

      expect(form.members()).toHaveLength(3);
    });

    it('lists only the customers with an order for the chosen day', () => {
      const { form } = openWithOrders([
        waiting('1', 'a1', '2026-12-16'),
        waiting('2', 'a1', '2026-12-16'),
        waiting('3', 'a2', '2026-12-17'), // another day
        waiting('4', 'a9', '2026-12-16'), // not a customer of this route
      ]);

      expect(
        form.customersWithOrders().map((row) => [row.customer, row.orders.map((o) => o.number)]),
      ).toEqual([['SS Gas Agency', ['ORD-1', 'ORD-2']]]);
      expect(form.orderCount()).toBe(2);
    });

    it('follows the day', () => {
      const { form } = openWithOrders([waiting('3', 'a2', '2026-12-17')]);
      expect(form.customersWithOrders()).toHaveLength(0);

      form.day.set(new Date(2026, 11, 17));

      expect(form.customersWithOrders().map((row) => row.customer)).toEqual(['Rao Stores']);
    });

    it('folds a customer away and opens it again', () => {
      const { form } = openWithOrders([waiting('1', 'a1', '2026-12-16')]);
      expect(form.isCollapsed('a1')).toBe(false);

      form.toggle('a1');
      expect(form.isCollapsed('a1')).toBe(true);
      expect(form.isCollapsed('a2')).toBe(false);

      form.toggle('a1');
      expect(form.isCollapsed('a1')).toBe(false);
    });

    it('shows each order number as a button that asks the page to open that order', () => {
      const { fixture } = openWithOrders([waiting('1', 'a1', '2026-12-16')]);
      const opened = jest.fn();
      fixture.componentInstance.orderOpened.subscribe(opened);

      const button = fixture.nativeElement.ownerDocument.body.querySelector(
        '.start-orders__order',
      ) as HTMLButtonElement;
      button.click();

      expect(button.textContent?.trim()).toBe('ORD-1');
      expect(opened).toHaveBeenCalledWith('1');
    });

    it('hides the orders of a folded customer and says so to a screen reader', () => {
      const { fixture, form } = openWithOrders([waiting('1', 'a1', '2026-12-16')]);
      form.toggle('a1');
      fixture.detectChanges();
      const body = fixture.nativeElement.ownerDocument.body as HTMLElement;

      expect(body.querySelector('.start-orders__order')).toBeNull();
      expect(body.querySelector('.start-orders__toggle')?.getAttribute('aria-expanded')).toBe(
        'false',
      );
    });

    it('says when nobody has an order yet', () => {
      const { fixture } = openWithOrders([]);

      expect(fixture.nativeElement.ownerDocument.body.textContent).toContain(
        '0 of 3 customers on Pune - Lonavala have 0 orders',
      );
    });
  });

  describe('orders added by hand', () => {
    const ASSIGN = 'http://test/api/v1/routes/r1/assign-order';

    function openWithExtras() {
      const opened = open(
        [master()],
        [
          waiting('1', 'a1', '2026-12-16'), // a customer of the route: joins by itself
          waiting('4', 'a9', '2026-12-16'),
          waiting('5', 'a8', '2026-12-18'),
        ],
      );
      opened.http.expectOne(`${API}/m1`).flush({ master_route: master(), members: MEMBERS });
      opened.fixture.detectChanges();
      return opened;
    }

    it('offers only the waiting orders that would not join by themselves', () => {
      const { form } = openWithExtras();

      expect(form.extraChoices().map((choice) => choice.id)).toEqual(['4', '5']);
    });

    it('moves an order from the choices to the list, and back when it is removed', () => {
      const { form } = openWithExtras();

      form.addExtra('4');
      expect(form.extraOrders().map((o) => o.number)).toEqual(['ORD-4']);
      expect(form.extraChoices().map((choice) => choice.id)).toEqual(['5']);

      form.removeExtra('4');
      expect(form.extraOrders()).toEqual([]);
      expect(form.extraChoices().map((choice) => choice.id)).toEqual(['4', '5']);
    });

    it('puts the added orders on the trip right after starting it', () => {
      const { fixture, form, http } = openWithExtras();
      const started = jest.fn();
      const missed = jest.fn();
      fixture.componentInstance.started.subscribe(started);
      fixture.componentInstance.extraOrdersMissed.subscribe(missed);
      form.driverId.set('d1');
      form.vehicleId.set('v1');
      form.addExtra('4');
      form.addExtra('5');

      form.save();
      http.expectOne(`${API}/m1/start`).flush({ id: 'r1' });
      const first = http.expectOne(ASSIGN);
      expect(first.request.body).toEqual({ order_id: '4' });
      expect(started).not.toHaveBeenCalled(); // not before every order is on
      first.flush({ id: 'r1' });
      const second = http.expectOne(ASSIGN);
      expect(second.request.body).toEqual({ order_id: '5' });
      second.flush({ id: 'r1' });

      expect(started).toHaveBeenCalledTimes(1);
      expect(missed).not.toHaveBeenCalled();
      expect(form.visible()).toBe(false);
    });

    it('keeps the trip and says how many went on when the server refuses one', () => {
      const { fixture, form, http } = openWithExtras();
      const started = jest.fn();
      const missed = jest.fn();
      fixture.componentInstance.started.subscribe(started);
      fixture.componentInstance.extraOrdersMissed.subscribe(missed);
      form.driverId.set('d1');
      form.vehicleId.set('v1');
      form.addExtra('4');
      form.addExtra('5');

      form.save();
      http.expectOne(`${API}/m1/start`).flush({ id: 'r1' });
      http.expectOne(ASSIGN).flush({ id: 'r1' });
      http
        .expectOne(ASSIGN)
        .flush(
          { error_code: 'X', title: 'Refused', detail: 'Already on a trip.', status: 409 },
          { status: 409, statusText: 'Conflict' },
        );

      expect(started).toHaveBeenCalledTimes(1);
      expect(missed).toHaveBeenCalledTimes(1);
      expect(missed.mock.calls[0][0]).toContain('only 1 of the 2 orders');
    });

    it('starts with no orders added when none were picked', () => {
      const { fixture, form, http } = openWithExtras();
      const started = jest.fn();
      fixture.componentInstance.started.subscribe(started);
      form.driverId.set('d1');
      form.vehicleId.set('v1');

      form.save();
      http.expectOne(`${API}/m1/start`).flush({ id: 'r1' });

      http.expectNone(ASSIGN);
      expect(started).toHaveBeenCalledTimes(1);
    });
  });

  it('picks the master route, and leaves the driver and van to choose', () => {
    const { form } = open([master()]);

    expect(form.masterId()).toBe('m1');
    expect(form.driverId()).toBeNull();
    expect(form.vehicleId()).toBeNull();
    expect(form.canSave()).toBe(false);
  });

  it('picks the only master route by itself, and asks when there are several', () => {
    expect(open([master()]).form.masterId()).toBe('m1');
    TestBed.resetTestingModule();
    expect(open([master(), master({ id: 'm2' })]).form.masterId()).toBeNull();
  });

  it('needs a master route, a driver and a van', () => {
    const { form } = open([master(), master({ id: 'm2' })]);
    expect(form.canSave()).toBe(false);

    form.onMasterChange('m1');
    expect(form.canSave()).toBe(false); // no driver or van yet

    form.driverId.set('d2');
    expect(form.canSave()).toBe(false); // no van yet

    form.vehicleId.set('v1');
    expect(form.canSave()).toBe(true);

    form.onMasterChange('m2'); // another route keeps the driver and van picked
    expect(form.canSave()).toBe(true);
  });

  it('starts the day with only the date, the driver and the van', () => {
    const { form, http } = open([master()]);
    form.driverId.set('d1');
    form.vehicleId.set('v1');

    form.save();

    const request = http.expectOne(`${API}/m1/start`);
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({
      route_date: '2026-12-16',
      driver_id: 'd1',
      vehicle_id: 'v1',
    });
  });

  it('says why a driver cannot be used', () => {
    const { fixture, form, http } = open([master()]);
    form.driverId.set('d1');
    form.vehicleId.set('v1');

    form.save();
    http.expectOne(`${API}/m1/start`).flush(
      {
        error_code: 'DRIVER_ALREADY_ON_TRIP',
        title: 'Busy',
        detail: 'This driver is already on a trip.',
        status: 409,
      },
      { status: 409, statusText: 'Conflict' },
    );
    fixture.detectChanges();

    expect(form.error()).toBeTruthy();
  });

  it('names each route in the list by its name and the first part of its places', () => {
    const long = master({
      name: 'Route 1',
      start: { latitude: 18.49, longitude: 73.88, label: 'Kondhwa Marg, Wanawadi, Pune, India' },
      end: { latitude: 18.51, longitude: 73.89, label: 'Gurudwara Guru Nanak Darbar, Pune Camp' },
    });
    const { form } = open([long]);

    expect(form.masterChoices().map((choice) => choice.label)).toEqual([
      'Route 1 · Kondhwa Marg to Gurudwara Guru Nanak Darbar',
    ]);
  });
});
