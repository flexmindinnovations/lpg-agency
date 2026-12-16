import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { ConfirmationService, MessageService } from 'primeng/api';
import { ApiConfiguration, problemDetailsInterceptor } from '@lpg/shared/data-access';
import { PERMISSION_CHECKER } from '@lpg/shared/util';
import { MasterRoutesPage } from './master-routes-page';

const API = 'http://test/api/v1';

const ROUTE = {
  id: 'm1',
  branch_id: 'b1',
  name: 'Pune - Lonavala',
  start: { latitude: 18.5, longitude: 73.8, label: 'Pune godown' },
  end: { latitude: 18.7, longitude: 73.4, label: 'Lonavala' },
  corridor_km: 3,
  covered_pincodes: [],
  is_active: true,
  member_count: 4,
  trips_on_day: 1,
  has_path: true,
  version: 1,
};

interface Row {
  id: string;
  road: string;
  status: string;
  member_count: number;
}

interface Page {
  ngOnInit: () => void;
  rows: () => Row[];
  columns: {
    header: string;
    cellRendererParams?: Record<string, unknown>;
  }[];
  searchQuery: { set: (value: string) => void };
  errorMessage: () => string | null;
  setActive: (id: string, isActive: boolean) => void;
  confirmDelete: (master: { id: string; name: string }) => void;
}

describe('MasterRoutesPage', () => {
  function open() {
    TestBed.configureTestingModule({
      imports: [MasterRoutesPage],
      providers: [
        provideHttpClient(withInterceptors([problemDetailsInterceptor])),
        provideHttpClientTesting(),
        provideRouter([]),
        MessageService,
        ConfirmationService,
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
        {
          provide: PERMISSION_CHECKER,
          useValue: signal({ permissions: new Set(['routes:manage']) }),
        },
      ],
    });
    const fixture = TestBed.createComponent(MasterRoutesPage);
    const page = fixture.componentInstance as unknown as Page;
    page.ngOnInit();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne(`${API}/admin/branches`).flush([{ id: 'b1', name: 'Pune' }]);
    return { page, http };
  }

  function list(http: HttpTestingController, items: unknown[]): void {
    http.expectOne((r) => r.url === `${API}/route-management/master-routes`).flush({ items });
  }

  it('lists the master routes with the road, the customers and the status', () => {
    const { page, http } = open();

    list(http, [ROUTE, { ...ROUTE, id: 'm2', name: 'Old route', is_active: false }]);

    expect(page.rows().map((r) => [r.id, r.road, r.status, r.member_count])).toEqual([
      ['m1', 'Pune godown to Lonavala', 'active', 4],
      ['m2', 'Pune godown to Lonavala', 'off', 4],
    ]);
  });

  it('searches by route name or place', () => {
    const { page, http } = open();
    list(http, [
      ROUTE,
      { ...ROUTE, id: 'm2', name: 'Pune - Satara', end: { ...ROUTE.end, label: 'Satara' } },
    ]);

    page.searchQuery.set('satara');

    expect(page.rows().map((r) => r.id)).toEqual(['m2']);
  });

  it('has one Actions column with edit, switch off and delete, and does not start trips', () => {
    const { page, http } = open();
    list(http, [ROUTE]);

    const actions = page.columns.filter((c) => c.header === 'Actions');
    expect(actions).toHaveLength(1);
    const items = actions[0]?.cellRendererParams?.['actions'] as { text: unknown }[];
    expect(items.map((a) => (typeof a.text === 'function' ? 'toggle' : a.text))).toEqual([
      'Edit',
      'toggle',
      'Delete',
    ]);
  });

  it('shows the road, customers and status, but nothing about trips or close times', () => {
    const { page, http } = open();
    list(http, [ROUTE]);

    expect(page.columns.map((c) => c.header)).toEqual([
      'Route',
      'Road',
      'Customers',
      'Status',
      'Actions',
    ]);
  });

  it('says so when the routes cannot be loaded', () => {
    const { page, http } = open();

    http
      .expectOne((r) => r.url === `${API}/route-management/master-routes`)
      .flush(
        { error_code: 'X', title: 'x', detail: 'x', status: 500 },
        { status: 500, statusText: 'x' },
      );

    expect(page.errorMessage()).toBeTruthy();
  });

  it('names the route, not its id, when switching it off finds it gone, then refreshes', () => {
    const { page, http } = open();
    list(http, [ROUTE]);

    page.setActive('m1', false);
    http
      .expectOne((r) => r.url === `${API}/route-management/master-routes/m1/active`)
      .flush(
        {
          error_code: 'RESOURCE_NOT_FOUND',
          title: 'Not found',
          detail: 'No master route visible with id 9cfffeab-f5e2-49f8-9c59-7798ca595a69.',
          status: 404,
        },
        { status: 404, statusText: 'Not Found' },
      );

    expect(page.errorMessage()).toContain('"Pune - Lonavala" could not be found');
    expect(page.errorMessage()).not.toMatch(/[0-9a-f]{8}-[0-9a-f]{4}/);
    list(http, []);
  });

  describe('deleting', () => {
    it('asks first, then deletes and refreshes the list', () => {
      const { page, http } = open();
      list(http, [ROUTE]);
      const confirmation = TestBed.inject(ConfirmationService);
      const ask = jest.spyOn(confirmation, 'confirm');

      page.confirmDelete(ROUTE);
      expect(ask).toHaveBeenCalledTimes(1);
      http.expectNone((r) => r.method === 'DELETE');

      ask.mock.calls[0]?.[0].accept?.();
      http
        .expectOne(
          (r) => r.method === 'DELETE' && r.url === `${API}/route-management/master-routes/m1`,
        )
        .flush(null, { status: 204, statusText: 'No Content' });
      list(http, []);
    });

    it('says so, in words, when trips were started from the route', () => {
      const { page, http } = open();
      list(http, [ROUTE]);
      const ask = jest.spyOn(TestBed.inject(ConfirmationService), 'confirm');

      page.confirmDelete(ROUTE);
      ask.mock.calls[0]?.[0].accept?.();
      http
        .expectOne((r) => r.method === 'DELETE')
        .flush(
          {
            error_code: 'CONFLICT',
            title: 'Conflict',
            detail:
              '"Pune - Lonavala" has had 2 trips started from it, so it cannot be deleted. Switch it off instead.',
            status: 409,
          },
          { status: 409, statusText: 'Conflict' },
        );

      expect(page.errorMessage()).toContain('Switch it off instead');
    });
  });
});
