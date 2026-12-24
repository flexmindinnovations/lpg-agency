import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ConfirmationService } from 'primeng/api';
import { StepFormComponent, type StepDefinition } from './step-form.component';
import { unsavedChangesGuard, type HasUnsavedChanges } from './unsaved-changes.guard';

const STEPS: StepDefinition[] = [
  { title: 'Supplier', description: 'Who you buy from' },
  { title: 'Contact' },
  { title: 'Review' },
];

@Component({
  standalone: true,
  imports: [StepFormComponent],
  template: `
    <lpg-step-form
      [steps]="steps"
      [(step)]="step"
      [beforeNext]="beforeNext"
      [saving]="saving()"
      saveLabel="Save vendor"
      (save)="saves = saves + 1"
      (cancelled)="cancels = cancels + 1"
    >
      <p class="body">Body of step {{ step() }}</p>
    </lpg-step-form>
  `,
})
class HostComponent {
  steps = STEPS;
  step = signal(1);
  saving = signal(false);
  saves = 0;
  cancels = 0;
  allowed = true;
  checked: number[] = [];
  beforeNext = (step: number): boolean => {
    this.checked.push(step);
    return this.allowed;
  };
}

describe('StepFormComponent', () => {
  function render() {
    const fixture = TestBed.createComponent(HostComponent);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const button = (label: string) =>
      [...el.querySelectorAll<HTMLButtonElement>('button')].find((b) =>
        b.textContent?.includes(label),
      );
    const click = (label: string) => {
      button(label)?.click();
      fixture.detectChanges();
    };
    return { fixture, host: fixture.componentInstance, el, button, click };
  }

  it('shows the first step: its title, its description, its body and no Back', () => {
    const { el, button } = render();
    expect(el.querySelector('.step-form__title')?.textContent).toContain('Supplier');
    expect(el.querySelector('.step-form__description')?.textContent).toContain('Who you buy from');
    expect(el.querySelector('.step-form__progress')?.textContent).toContain('Step 1 of 3');
    expect(el.querySelector('.body')?.textContent).toContain('Body of step 1');
    expect(button('Back')).toBeUndefined();
    expect(button('Next')).toBeDefined();
    expect(button('Save vendor')).toBeUndefined();
  });

  it('keeps Next enabled and stays on the step while the host says it is not valid', () => {
    const { host, click, button } = render();
    host.allowed = false;
    expect(button('Next')?.disabled).toBe(false);

    click('Next');

    expect(host.checked).toEqual([1]);
    expect(host.step()).toBe(1);
  });

  it('moves forward when the step is valid, and back again', () => {
    const { host, click, button } = render();

    click('Next');
    expect(host.step()).toBe(2);
    expect(button('Back')).toBeDefined();

    click('Back');
    expect(host.step()).toBe(1);
  });

  it('puts Save on the last step, in place of Next', () => {
    const { host, click, button } = render();
    click('Next');
    click('Next');

    expect(host.step()).toBe(3);
    expect(button('Next')).toBeUndefined();
    click('Save vendor');
    expect(host.saves).toBe(1);
  });

  it('does not run beforeNext on the last step or move past it', () => {
    const { host, fixture } = render();
    host.step.set(3);
    fixture.detectChanges();
    host.checked = [];
    const stepForm = fixture.debugElement.children[0].componentInstance as StepFormComponent;

    stepForm.goTo(9);

    expect(host.step()).toBe(3);
    expect(host.checked).toEqual([]);
  });

  it('shows a busy Save that cannot be pressed twice', () => {
    const { host, fixture, click, button, el } = render();
    click('Next');
    click('Next');
    host.saving.set(true);
    fixture.detectChanges();

    expect(button('Save vendor')?.disabled).toBe(true);
    expect(el.querySelector('.pi-spinner')).not.toBeNull();
    button('Save vendor')?.click();
    expect(host.saves).toBe(0);
  });

  it('tells the host when Cancel is pressed', () => {
    const { host, click } = render();
    click('Cancel');
    expect(host.cancels).toBe(1);
  });

  it('lets the host send the user to an earlier step (the Review links)', () => {
    const { host, fixture } = render();
    host.step.set(3);
    fixture.detectChanges();

    host.step.set(1);
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).querySelector('.body')?.textContent).toContain(
      'Body of step 1',
    );
  });

  it('moves focus to the new step heading, so a screen reader announces it', async () => {
    const { fixture, click, el } = render();
    click('Next');
    await fixture.whenStable();

    expect(document.activeElement).toBe(el.querySelector('.step-form__title'));
  });

  it('names the card by its heading', () => {
    const { el } = render();
    const card = el.querySelector('.step-form__card');
    const heading = el.querySelector('.step-form__title');
    expect(card?.getAttribute('aria-labelledby')).toBe(heading?.id);
  });
});

describe('unsavedChangesGuard', () => {
  function run(page: HasUnsavedChanges) {
    return TestBed.runInInjectionContext(() =>
      unsavedChangesGuard(page, {} as never, {} as never, {} as never),
    );
  }

  beforeEach(() => TestBed.configureTestingModule({ providers: [ConfirmationService] }));

  it('lets a page with nothing typed go without asking', () => {
    const confirm = jest.spyOn(TestBed.inject(ConfirmationService), 'confirm');
    expect(run({ hasUnsavedChanges: () => false })).toBe(true);
    expect(confirm).not.toHaveBeenCalled();
  });

  it('asks when there are changes, and Leave lets the user go', async () => {
    const confirm = jest
      .spyOn(TestBed.inject(ConfirmationService), 'confirm')
      .mockImplementation((c) => c.accept?.() as never);
    const result = run({ hasUnsavedChanges: () => true });

    await expect(result).resolves.toBe(true);
    expect(confirm.mock.calls[0][0].header).toBe('Leave without saving?');
  });

  it('keeps the user on the page when they choose Stay', async () => {
    jest
      .spyOn(TestBed.inject(ConfirmationService), 'confirm')
      .mockImplementation((c) => c.reject?.() as never);

    await expect(run({ hasUnsavedChanges: () => true })).resolves.toBe(false);
  });
});
