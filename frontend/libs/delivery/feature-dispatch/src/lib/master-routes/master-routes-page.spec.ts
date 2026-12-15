import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { MessageService } from 'primeng/api';
import { ApiConfiguration } from '@lpg/shared/data-access';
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
  startable: () => { id: string }[];
  columns: {
    header: string;
    cellRendererParams?: Record<string, unknown>;
  }[];
  searchQuery: { set: (value: string) => void };
  errorMessage: () => string | null;
}

describe('MasterRoutesPage', () => {
  function open() {
    TestBed.configureTestingModule({
      imports: [MasterRoutesPage],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([]),
        MessageService,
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
    http.expectOne((r) => r.url === `${API}/drivers`).flush({ items: [], total: 0 });
    http.expectOne((r) => r.url === `${API}/employees`).flush({ items: [], total: 0 });
    http.expectOne((r) => r.url === `${API}/vehicles`).flush({ items: [], total: 0 });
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

  it('offers only the switched-on ones to start', () => {
    const { page, http } = open();

    list(http, [ROUTE, { ...ROUTE, id: 'm2', is_active: false }]);

    expect(page.startable().map((m) => m.id)).toEqual(['m1']);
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

  it('has one Actions column with start, edit and switch off', () => {
    const { page, http } = open();
    list(http, [ROUTE]);

    const actions = page.columns.filter((c) => c.header === 'Actions');
    expect(actions).toHaveLength(1);
    const items = actions[0]?.cellRendererParams?.['actions'] as { text: unknown }[];
    expect(items.map((a) => (typeof a.text === 'function' ? 'toggle' : a.text))).toEqual([
      'Start a trip',
      'Edit',
      'toggle',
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
});
