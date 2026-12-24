import type { Meta, StoryObj } from '@storybook/angular';
import { moduleMetadata } from '@storybook/angular';
import { Component, signal } from '@angular/core';
import { StepFormComponent, type StepDefinition } from './step-form.component';

@Component({
  selector: 'lpg-step-form-story-host',
  standalone: true,
  imports: [StepFormComponent],
  template: `
    <lpg-step-form [steps]="steps" [(step)]="step" saveLabel="Save vendor">
      <p style="margin: 0;">The fields of step {{ step() }} go here.</p>
    </lpg-step-form>
  `,
})
class StepFormStoryHost {
  readonly steps: StepDefinition[] = [
    { title: 'Supplier', description: 'Who the cylinders are bought from.' },
    { title: 'Contact and address' },
    { title: 'Tax and payment' },
    { title: 'Review', description: 'Check everything before saving.' },
  ];
  readonly step = signal(1);
}

const meta: Meta<StepFormStoryHost> = {
  title: 'Shared UI/Step Form',
  component: StepFormStoryHost,
  decorators: [moduleMetadata({ imports: [StepFormComponent] })],
};
export default meta;
type Story = StoryObj<StepFormStoryHost>;

export const Default: Story = {};
