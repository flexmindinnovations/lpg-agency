import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ExpenseCategoryService } from './expense-category.service';
import { ApiConfiguration } from './generated/api-configuration';

describe('ExpenseCategoryService', () => {
  let service: ExpenseCategoryService;
  let http: HttpTestingController;

  const fuel = { id: 'c-1', name: 'Fuel', is_active: true };

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'https://api.test' } },
      ],
    });
    service = TestBed.inject(ExpenseCategoryService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('lists every category, switched-off ones included, for the settings page', () => {
    let received: unknown;
    service.listCategories().subscribe((items) => (received = items));

    const req = http.expectOne('https://api.test/api/v1/expense-categories');
    expect(req.request.method).toBe('GET');
    req.flush([fuel]);

    expect(received).toEqual([fuel]);
  });

  it('asks only for the active ones when an expense is being entered', () => {
    service.listCategories({ activeOnly: true }).subscribe();

    const req = http.expectOne('https://api.test/api/v1/expense-categories?active_only=true');
    req.flush([fuel]);
  });

  it('adds a category by its name', () => {
    let received: unknown;
    service.createCategory('Rent').subscribe((c) => (received = c));

    const req = http.expectOne('https://api.test/api/v1/expense-categories');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ name: 'Rent' });
    req.flush({ id: 'c-2', name: 'Rent', is_active: true });

    expect(received).toEqual({ id: 'c-2', name: 'Rent', is_active: true });
  });

  it('renames and switches a category with the names the server uses', () => {
    service.updateCategory('c-1', { name: 'Diesel', isActive: false }).subscribe();

    const req = http.expectOne('https://api.test/api/v1/expense-categories/c-1');
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toEqual({ name: 'Diesel', is_active: false });
    req.flush({ id: 'c-1', name: 'Diesel', is_active: false });
  });
});
