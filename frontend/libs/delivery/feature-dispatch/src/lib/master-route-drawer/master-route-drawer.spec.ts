import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import {
  ApiConfiguration,
  type BranchResponse,
  type MasterRouteResponse,
} from '@lpg/shared/data-access';
import { MasterRouteDrawer } from './master-route-drawer';
import type { PlaceChoice } from '../place-search';

const API = 'http://test/api/v1/route-management/master-routes';
const BRANCHES = [{ id: 'b1', name: 'Pune' }] as BranchResponse[];
const PUNE: PlaceChoice = {
  id: '18.52,73.85',
  label: 'Pune godown',
  latitude: 18.52,
  longitude: 73.85,
  pincode: '411001',
};
const LONAVALA: PlaceChoice = {
  ...PUNE,
  id: '18.75,73.4',
  label: 'Lonavala',
  latitude: 18.75,
  longitude: 73.4,
};

const EXISTING = {
  id: 'm1',
  branch_id: 'b1',
  name: 'Pune - Lonavala',
  start: { latitude: 18.52, longitude: 73.85, label: 'Pune godown' },
  end: { latitude: 18.75, longitude: 73.4, label: 'Lonavala' },
  via_points: [{ latitude: 18.6, longitude: 73.7, label: 'Talegaon' }],
  is_active: true,
} as unknown as MasterRouteResponse;

interface Form {
  name: { (): string; set: (value: string) => void };
  start: { set: (value: PlaceChoice | null) => void };
  end: { set: (value: PlaceChoice | null) => void };
  byHand: { set: (value: boolean) => void };
  manualStart: { set: (value: unknown) => void };
  manualEnd: { set: (value: unknown) => void };
  canSave: () => boolean;
  title: () => string;
  error: () => string | null;
  save: () => void;
}

describe('MasterRouteDrawer', () => {
  function open(master: MasterRouteResponse | null = null) {
    TestBed.configureTestingModule({
      imports: [MasterRouteDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
      ],
    });
    const fixture = TestBed.createComponent(MasterRouteDrawer);
    fixture.componentRef.setInput('branches', BRANCHES);
    fixture.componentRef.setInput('master', master);
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    return {
      fixture,
      form: fixture.componentInstance as unknown as Form,
      http: TestBed.inject(HttpTestingController),
    };
  }

  function fill(form: Form): void {
    form.name.set('Pune - Lonavala');
    form.start.set(PUNE);
    form.end.set(LONAVALA);
  }

  it('is a new master route when none is given, on the only branch', () => {
    const { form } = open();

    expect(form.title()).toBe('New master route');
    expect(form.canSave()).toBe(false);
  });

  it('needs a name, a start and an end before it can be saved', () => {
    const { form } = open();
    form.start.set(PUNE);
    form.end.set(LONAVALA);
    expect(form.canSave()).toBe(false);

    form.name.set('  ');
    expect(form.canSave()).toBe(false);

    form.name.set('Pune - Lonavala');
    expect(form.canSave()).toBe(true);
  });

  it('creates the master route from a name and a road, and sends nothing else', () => {
    const { form, http } = open();
    fill(form);

    form.save();

    const request = http.expectOne(API);
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({
      branch_id: 'b1',
      name: 'Pune - Lonavala',
      start: { latitude: 18.52, longitude: 73.85, label: 'Pune godown' },
      end: { latitude: 18.75, longitude: 73.4, label: 'Lonavala' },
      via_points: [],
    });
  });

  it('can be filled in by hand when place search is not available', () => {
    const { form, http } = open();
    form.name.set('Hand route');
    form.byHand.set(true);
    form.manualStart.set({ label: 'Godown', latitude: 18.5, longitude: 73.8 });
    form.manualEnd.set({ label: 'Depot', latitude: 18.7, longitude: 73.4 });

    expect(form.canSave()).toBe(true);
    form.save();

    const body = http.expectOne(API).request.body;
    expect(body.start).toEqual({ latitude: 18.5, longitude: 73.8, label: 'Godown' });
    expect(body.end.label).toBe('Depot');
  });

  it('shows the master route being changed and saves it with a PUT', () => {
    const { form, http } = open(EXISTING);

    expect(form.title()).toBe('Edit master route');
    expect(form.name()).toBe('Pune - Lonavala');

    form.name.set('Pune - Lonavala (new)');
    form.save();

    const request = http.expectOne(`${API}/m1`);
    expect(request.request.method).toBe('PUT');
    expect(request.request.body.name).toBe('Pune - Lonavala (new)');
    expect(request.request.body.via_points).toEqual(EXISTING.via_points);
  });

  it('says why a name is refused', () => {
    const { fixture, form, http } = open();
    fill(form);

    form.save();
    http.expectOne(API).flush(
      {
        error_code: 'VALIDATION_FAILED',
        title: 'Validation failed',
        detail: 'Another master route already has this name.',
        status: 422,
      },
      { status: 422, statusText: 'Unprocessable' },
    );
    fixture.detectChanges();

    expect(form.error()).toBeTruthy();
    expect(form.canSave()).toBe(true);
  });
});
