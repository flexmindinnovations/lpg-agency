import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { ApiConfiguration, NotifyService } from '@lpg/shared/data-access';
import { ExpenseCategoriesPage } from './expense-categories-page';

const API = 'http://test/api/v1';
const CATEGORIES = [
  { id: 'c-1', name: 'Fuel', is_active: true },
  { id: 'c-2', name: 'Tea and sundries', is_active: false },
];

describe('ExpenseCategoriesPage', () => {
  let fixture: ComponentFixture<ExpenseCategoriesPage>;
  let http: HttpTestingController;
  const notify = { success: jest.fn(), warn: jest.fn() };
  const c = () => fixture.componentInstance as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

  const flushList = (items: unknown[] = CATEGORIES) =>
    http.expectOne(`${API}/expense-categories`).flush(items);

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ExpenseCategoriesPage],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideNoopAnimations(),
        { provide: NotifyService, useValue: notify },
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(ExpenseCategoriesPage);
    http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
    flushList();
  });

  afterEach(() => {
    http.verify();
    jest.clearAllMocks();
  });

  it('lists every category, reading a switched-off one as switched off', () => {
    expect(
      c()
        ['rows']()
        .map((r: { name: string; state: string }) => [r.name, r.state]),
    ).toEqual([
      ['Fuel', 'active'],
      ['Tea and sundries', 'off'],
    ]);
  });

  it('adds a category by its trimmed name, then reloads the list', () => {
    c()['openAdd']();
    c()['form'].setValue({ name: '  Rent ' });

    c()['submit']();
    const req = http.expectOne(`${API}/expense-categories`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ name: 'Rent' });
    req.flush({ id: 'c-3', name: 'Rent', is_active: true });

    expect(notify.success).toHaveBeenCalledWith('Category added.');
    expect(c()['dialogOpen']()).toBe(false);
    flushList([...CATEGORIES, { id: 'c-3', name: 'Rent', is_active: true }]);
    expect(c()['rows']()).toHaveLength(3);
  });

  it('does not save a blank name', () => {
    c()['openAdd']();
    c()['form'].setValue({ name: '   ' });

    c()['submit']();

    http.expectNone(`${API}/expense-categories`);
    expect(c()['form'].controls.name.touched).toBe(true);
  });

  it('renames a category and keeps it as on or off as it was', () => {
    c()['openRename'](CATEGORIES[1]);
    expect(c()['form'].getRawValue().name).toBe('Tea and sundries');
    c()['form'].setValue({ name: 'Tea' });

    c()['submit']();
    const req = http.expectOne(`${API}/expense-categories/c-2`);
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toEqual({ name: 'Tea', is_active: false });
    req.flush({ id: 'c-2', name: 'Tea', is_active: false });

    expect(notify.success).toHaveBeenCalledWith('Category renamed.');
    flushList();
  });

  it('switches a category off, and on again, without asking', () => {
    c()['toggle'](CATEGORIES[0]);
    const off = http.expectOne(`${API}/expense-categories/c-1`);
    expect(off.request.body).toEqual({ name: 'Fuel', is_active: false });
    off.flush({ id: 'c-1', name: 'Fuel', is_active: false });
    expect(notify.success).toHaveBeenCalledWith('Fuel switched off.');
    flushList();

    c()['toggle'](CATEGORIES[1]);
    const on = http.expectOne(`${API}/expense-categories/c-2`);
    expect(on.request.body).toEqual({ name: 'Tea and sundries', is_active: true });
    on.flush({ id: 'c-2', name: 'Tea and sundries', is_active: true });
    expect(notify.success).toHaveBeenCalledWith('Tea and sundries switched on.');
    flushList();
  });

  it('stays open and can be tried again when the name is taken', () => {
    c()['openAdd']();
    c()['form'].setValue({ name: 'Fuel' });

    c()['submit']();
    http
      .expectOne(`${API}/expense-categories`)
      .flush({ detail: 'taken' }, { status: 409, statusText: 'Conflict' });

    expect(c()['dialogOpen']()).toBe(true);
    expect(c()['busy']()).toBe(false);
  });

  it('labels each row action for what it does to that category', () => {
    const actions = (c()['columns'] as { field: string; cellRendererParams?: any }[]) // eslint-disable-line @typescript-eslint/no-explicit-any
      .find((column) => column.field === 'actions')?.cellRendererParams.actions as {
      label: (row: unknown) => string;
    }[];

    expect(actions.map((a) => a.label({ ...CATEGORIES[0], state: 'active' }))).toEqual([
      'Rename the category Fuel',
      'Switch off the category Fuel',
    ]);
    expect(actions[1].label({ ...CATEGORIES[1], state: 'off' })).toBe(
      'Switch on the category Tea and sundries',
    );
  });
});
