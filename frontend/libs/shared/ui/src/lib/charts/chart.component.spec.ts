import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ChartComponent, ChartDrawQueue } from './chart.component';

interface FakeChart {
  setOption: jest.Mock;
  on: jest.Mock;
  resize: jest.Mock;
  dispose: jest.Mock;
  getWidth: () => number;
  getHeight: () => number;
}

const mockCharts: FakeChart[] = [];

jest.mock('echarts/core', () => ({
  use: jest.fn(),
  init: jest.fn(() => {
    const chart: FakeChart = {
      setOption: jest.fn(),
      on: jest.fn(),
      resize: jest.fn(),
      dispose: jest.fn(),
      getWidth: () => 300,
      getHeight: () => 200,
    };
    mockCharts.push(chart);
    return chart;
  }),
}));
jest.mock('echarts/charts', () => ({}));
jest.mock('echarts/components', () => ({}));
jest.mock('echarts/renderers', () => ({}));

/** Calls the last ResizeObserver callback, as the browser would. */
let reportResize: () => void = () => undefined;

class FakeResizeObserver {
  constructor(callback: () => void) {
    reportResize = callback;
  }
  observe(): void {
    // The browser reports the observed size once on observe.
  }
  disconnect(): void {
    // Nothing to release.
  }
}

@Component({
  standalone: true,
  imports: [ChartComponent],
  template: `
    @for (n of charts(); track n) {
      <lpg-chart [option]="{ series: [] }" [label]="'Chart ' + n" />
    }
  `,
})
class HostComponent {
  readonly charts = signal([1, 2, 3]);
}

describe('ChartComponent', () => {
  beforeEach(() => {
    jest.useFakeTimers();
    mockCharts.length = 0;
    (globalThis as { ResizeObserver?: unknown }).ResizeObserver = FakeResizeObserver;
  });

  afterEach(() => jest.useRealTimers());

  function render() {
    const fixture = TestBed.createComponent(HostComponent);
    fixture.detectChanges();
    TestBed.tick();
    return fixture;
  }

  it('draws one chart per task, so a page of charts does not block the browser', () => {
    render();
    expect(mockCharts).toHaveLength(0);

    jest.advanceTimersToNextTimer();
    expect(mockCharts).toHaveLength(1);

    jest.advanceTimersToNextTimer();
    jest.advanceTimersToNextTimer();
    expect(mockCharts).toHaveLength(3);
    expect(mockCharts.every((chart) => chart.setOption.mock.calls.length === 1)).toBe(true);
  });

  it('does not draw a chart that left the page before its turn', () => {
    const fixture = render();
    fixture.componentInstance.charts.set([1]);
    fixture.detectChanges();

    jest.runAllTimers();
    expect(mockCharts).toHaveLength(1);
  });

  it('redraws on resize only when the size changed', () => {
    const fixture = render();
    jest.runAllTimers();
    const element = (fixture.nativeElement as HTMLElement).querySelectorAll<HTMLElement>(
      '.chart',
    )[2];
    const size = (width: number, height: number) => {
      Object.defineProperty(element, 'clientWidth', { value: width, configurable: true });
      Object.defineProperty(element, 'clientHeight', { value: height, configurable: true });
    };

    size(300, 200);
    reportResize();
    expect(mockCharts[2].resize).not.toHaveBeenCalled();

    size(420, 200);
    reportResize();
    expect(mockCharts[2].resize).toHaveBeenCalledTimes(1);
  });
});

describe('ChartDrawQueue', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it('runs queued work in order, one item per task', () => {
    const queue = new ChartDrawQueue();
    const ran: number[] = [];
    queue.add(() => ran.push(1));
    queue.add(() => ran.push(2));

    expect(ran).toEqual([]);
    jest.advanceTimersToNextTimer();
    expect(ran).toEqual([1]);
    queue.add(() => ran.push(3));
    jest.advanceTimersToNextTimer();
    jest.advanceTimersToNextTimer();
    expect(ran).toEqual([1, 2, 3]);
  });
});
