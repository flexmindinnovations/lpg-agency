import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { ApiConfiguration } from '@lpg/shared/data-access';
import { InputGstDrawer, currentFinancialYear, monthLabel } from './input-gst-drawer';

describe('input GST helpers', () => {
  it('works out the financial year from April to March', () => {
    expect(currentFinancialYear(new Date(2026, 11, 24))).toEqual({
      from: '2026-04-01',
      to: '2027-03-31',
    });
    expect(currentFinancialYear(new Date(2027, 1, 10))).toEqual({
      from: '2026-04-01',
      to: '2027-03-31',
    });
    expect(currentFinancialYear(new Date(2026, 3, 1)).from).toBe('2026-04-01');
  });

  it('names a month from its first day', () => {
    expect(monthLabel('2026-12-01')).toBe('Dec 2026');
    expect(monthLabel('nonsense')).toBe('nonsense');
  });
});

describe('InputGstDrawer', () => {
  let fixture: ComponentFixture<InputGstDrawer>;
  let http: HttpTestingController;
  const c = () => fixture.componentInstance as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [InputGstDrawer],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideNoopAnimations(),
        { provide: ApiConfiguration, useValue: { rootUrl: 'http://test' } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(InputGstDrawer);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('asks for nothing until it is opened, then reads the financial year', () => {
    fixture.detectChanges();
    http.expectNone((r) => r.url.endsWith('/vendor-bills/input-gst'));

    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    const req = http.expectOne((r) => r.url === 'http://test/api/v1/vendor-bills/input-gst');
    expect(req.request.params.get('date_from')).toMatch(/^\d{4}-04-01$/);
    expect(req.request.params.get('date_to')).toMatch(/^\d{4}-03-31$/);
    const month = { month: '2026-12-01', taxable_value: '100.00', tax_total: '18.00' };
    req.flush({ items: [month], taxable_value: '100.00', tax_total: '18.00' });

    expect(c()['months']()).toEqual([month]);
    expect(c()['summary']().tax_total).toBe('18.00');
  });

  it('waits for both ends of a range before asking again', () => {
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    http
      .expectOne((r) => r.url.endsWith('/vendor-bills/input-gst'))
      .flush({ items: [], taxable_value: '0.00', tax_total: '0.00' });

    c()['onRange']({ from: '2026-12-01', to: null });
    http.expectNone((r) => r.url.endsWith('/vendor-bills/input-gst'));

    c()['onRange']({ from: '2026-12-01', to: '2026-12-31' });
    const req = http.expectOne((r) => r.url.endsWith('/vendor-bills/input-gst'));
    expect(req.request.params.get('date_to')).toBe('2026-12-31');
    req.flush({ items: [], taxable_value: '0.00', tax_total: '0.00' });
  });

  it('shows what went wrong when the figures cannot be read', () => {
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();
    http
      .expectOne((r) => r.url.endsWith('/vendor-bills/input-gst'))
      .flush({ detail: 'x' }, { status: 500, statusText: 'Server Error' });

    expect(c()['loadError']()).toBeTruthy();
    expect(c()['loading']()).toBe(false);
  });
});
