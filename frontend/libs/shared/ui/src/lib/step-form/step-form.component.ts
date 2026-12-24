import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Injector,
  afterNextRender,
  computed,
  inject,
  input,
  model,
  output,
  viewChild,
} from '@angular/core';
import { ButtonDirective } from 'primeng/button';
import { StepperModule } from 'primeng/stepper';

/** One step: the title shows in the stepper and as the heading of its card. */
export interface StepDefinition {
  readonly title: string;
  /** One line under the heading that says what the step asks for. */
  readonly description?: string;
}

let nextId = 0;

/**
 * A form that is a page of steps, not a drawer: a stepper, a card holding the
 * current step, and Back, Next, Cancel and Save. It is the shape of the Add a
 * new customer flow, for any form of more than about eight fields or several
 * groups (AGENTS.md, "Dashboard UI conventions").
 *
 * The host owns the form and the step bodies: it projects the body of the
 * current step (`@switch (step())`) and, through `beforeNext`, says whether the
 * step may be left. `beforeNext` is where the host marks the step's fields
 * touched (`validateForSubmit`), so Next stays enabled and an invalid step
 * shows its messages instead of a dead button (QA DA-29).
 *
 * ```html
 * <lpg-step-form [steps]="steps" [(step)]="step" [beforeNext]="stepIsValid"
 *   [saving]="saving()" saveLabel="Save vendor" (save)="save()" (cancelled)="leave()">
 *   @switch (step()) { @case (1) { ... } @case (2) { ... } }
 * </lpg-step-form>
 * ```
 */
@Component({
  selector: 'lpg-step-form',
  standalone: true,
  imports: [StepperModule, ButtonDirective],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="step-form">
      <p-stepper [value]="step()" [linear]="true" (valueChange)="onStepperChange($event)">
        <p-step-list>
          @for (item of steps(); track item.title; let index = $index) {
            <p-step [value]="index + 1">{{ item.title }}</p-step>
          }
        </p-step-list>
      </p-stepper>

      <section class="step-form__card" [attr.aria-labelledby]="headingId">
        <header class="step-form__header">
          <h2 #heading class="step-form__title" tabindex="-1" [id]="headingId">
            {{ current().title }}
          </h2>
          <p class="step-form__progress">Step {{ step() }} of {{ steps().length }}</p>
          @if (current().description) {
            <p class="step-form__description">{{ current().description }}</p>
          }
        </header>

        <div class="step-form__body">
          <ng-content />
        </div>

        <footer class="step-form__actions">
          <button pButton type="button" severity="secondary" text (click)="cancelled.emit()">
            <span>Cancel</span>
          </button>
          <div class="step-form__actions-main">
            @if (!isFirst()) {
              <button pButton type="button" severity="secondary" (click)="back()">
                <i class="pi pi-arrow-left"></i><span>Back</span>
              </button>
            }
            @if (isLast()) {
              <button pButton type="button" [disabled]="saving()" (click)="save.emit()">
                @if (saving()) {
                  <i class="pi pi-spin pi-spinner"></i>
                }
                <span>{{ saveLabel() }}</span>
              </button>
            } @else {
              <button pButton type="button" (click)="next()">
                <span>Next</span><i class="pi pi-arrow-right"></i>
              </button>
            }
          </div>
        </footer>
      </section>
    </div>
  `,
  styles: [
    `
      :host {
        display: block;
      }

      .step-form {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-lg);
        max-inline-size: 56rem;
        margin-inline: auto;
        padding-block-end: var(--spacing-2xl);
      }

      .step-form__card {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-lg);
        background: var(--component-card-background);
        border: var(--border-width) solid var(--component-card-border);
        border-radius: var(--radius-card);
        padding: var(--component-card-padding);
      }

      .step-form__header {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-xs);
        border-block-end: var(--border-width) solid var(--color-border-default);
        padding-block-end: var(--spacing-sm);
      }

      .step-form__title {
        margin: 0;
        font-size: var(--typography-heading2-font-size);
        font-weight: var(--typography-heading2-font-weight);
        color: var(--color-text-primary);
        letter-spacing: -0.01em;
      }

      /* Focus moves here on every step change so a screen reader announces it;
         the heading is not a control, so it shows no ring. */
      .step-form__title:focus {
        outline: none;
      }

      .step-form__progress,
      .step-form__description {
        margin: 0;
        color: var(--color-text-secondary);
        font-size: var(--typography-body-small-font-size);
      }

      .step-form__body {
        display: flex;
        flex-direction: column;
        gap: var(--spacing-md);
      }

      .step-form__actions {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--spacing-sm);
        border-block-start: var(--border-width) solid var(--color-border-default);
        padding-block-start: var(--spacing-md);
      }

      .step-form__actions-main {
        display: flex;
        align-items: center;
        gap: var(--spacing-sm);
      }

      /* On a phone only the current step keeps its title; the others show
         their number, so the stepper never scrolls sideways. */
      @media (max-width: 600px) {
        :host ::ng-deep .p-step:not(.p-step-active) .p-step-title {
          display: none;
        }

        .step-form__actions {
          flex-direction: column-reverse;
          align-items: stretch;
        }

        .step-form__actions-main {
          flex-direction: column-reverse;
          align-items: stretch;
        }
      }
    `,
  ],
})
export class StepFormComponent {
  private readonly injector = inject(Injector);
  private readonly heading = viewChild<ElementRef<HTMLElement>>('heading');

  readonly steps = input.required<readonly StepDefinition[]>();
  /** The current step, counted from 1. Two-way, so a Review step can send the user back to one. */
  readonly step = model(1);
  /**
   * Called before moving forward from `step`; return false to stay. The host
   * marks the step's fields touched here so their messages show.
   */
  readonly beforeNext = input<(step: number) => boolean>(() => true);
  readonly saving = input(false);
  readonly saveLabel = input('Save');

  /** The last step's Save button. The host checks the whole form (and may go back to a step). */
  readonly save = output<void>();
  readonly cancelled = output<void>();

  protected readonly headingId = `step-form-title-${nextId++}`;
  protected readonly current = computed(() => {
    const steps = this.steps();
    return steps[Math.min(Math.max(this.step(), 1), steps.length) - 1];
  });
  protected readonly isFirst = computed(() => this.step() <= 1);
  protected readonly isLast = computed(() => this.step() >= this.steps().length);

  protected next(): void {
    if (this.isLast() || !this.beforeNext()(this.step())) return;
    this.goTo(this.step() + 1);
  }

  protected back(): void {
    if (!this.isFirst()) this.goTo(this.step() - 1);
  }

  /** The stepper only lets a user click a step they have already passed. */
  protected onStepperChange(value: number | undefined): void {
    if (typeof value === 'number' && value < this.step()) this.goTo(value);
  }

  /** Move to a step and put focus on its heading. */
  goTo(step: number): void {
    const target = Math.min(Math.max(step, 1), this.steps().length);
    this.step.set(target);
    afterNextRender(() => this.heading()?.nativeElement.focus(), { injector: this.injector });
  }
}
