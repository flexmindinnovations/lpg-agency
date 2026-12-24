import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { By } from '@angular/platform-browser';
import { DatePicker } from 'primeng/datepicker';
import { DateRangeFilterComponent } from './date-range-filter.component';

describe('DateRangeFilterComponent', () => {
  let fixture: ComponentFixture<DateRangeFilterComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [DateRangeFilterComponent],
      providers: [provideNoopAnimations()],
    }).compileComponents();
    fixture = TestBed.createComponent(DateRangeFilterComponent);
    fixture.detectChanges();
  });

  const picker = () =>
    fixture.debugElement.query(By.directive(DatePicker)).componentInstance as DatePicker;

  it('opens the calendar on focus unless told not to', () => {
    expect(picker().showOnFocus()).toBe(true);

    fixture.componentRef.setInput('showOnFocus', false);
    fixture.detectChanges();
    expect(picker().showOnFocus()).toBe(false);
  });

  it('waits for both ends of a range, and reports a cleared one', () => {
    const emitted: unknown[] = [];
    fixture.componentInstance.rangeChange.subscribe((range) => emitted.push(range));
    const change = (value: unknown) =>
      (fixture.componentInstance as unknown as { onChange(v: unknown): void }).onChange(value);

    change([new Date(2026, 11, 1), null]);
    expect(emitted).toEqual([]);

    change([new Date(2026, 11, 1), new Date(2026, 11, 31)]);
    expect(emitted).toEqual([{ from: '2026-12-01', to: '2026-12-31' }]);

    change(null);
    expect(emitted[1]).toEqual({ from: null, to: null });
  });
});
