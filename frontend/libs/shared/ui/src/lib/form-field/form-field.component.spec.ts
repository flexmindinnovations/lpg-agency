import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { FormFieldComponent, validateForSubmit } from './form-field.component';

@Component({
  standalone: true,
  imports: [FormFieldComponent, ReactiveFormsModule],
  template: `
    <form [formGroup]="form" (ngSubmit)="submitted = true">
      <lpg-form-field label="Code" for="code" [control]="form.controls.code">
        <input id="code" formControlName="code" />
      </lpg-form-field>
      <button type="submit">Save</button>
    </form>
  `,
})
class FormHostComponent {
  form = new FormGroup({ code: new FormControl('', { validators: [Validators.required] }) });
  submitted = false;
}

@Component({
  standalone: true,
  imports: [FormFieldComponent, ReactiveFormsModule],
  template: `
    <lpg-form-field
      label="First name"
      for="fn"
      [control]="ctrl"
      hint="As on their ID"
      [messages]="{ required: 'First name is required' }"
    >
      <input id="fn" [formControl]="ctrl" />
    </lpg-form-field>
  `,
})
class HostComponent {
  ctrl = new FormControl('', { validators: [Validators.required] });
}

@Component({
  standalone: true,
  imports: [FormFieldComponent, ReactiveFormsModule],
  template: `
    <form [formGroup]="form" (ngSubmit)="submits = submits + 1">
      <lpg-form-field label="Code" for="code" [control]="form.controls.code">
        <input id="code" formControlName="code" />
      </lpg-form-field>
      @if (showName) {
        <lpg-form-field label="Name" for="name" [control]="form.controls.name">
          <input id="name" formControlName="name" />
        </lpg-form-field>
      }
      <button type="submit">Save</button>
    </form>
  `,
})
class ReopenedFormHost {
  form = new FormGroup({
    code: new FormControl('', { validators: [Validators.required] }),
    name: new FormControl('', { validators: [Validators.required] }),
  });
  showName = false;
  submits = 0;
}

/** A drawer or dialog keeps its form alive; reopening it only calls `reset()`. */
describe('FormFieldComponent after a reset', () => {
  function submitEmptyThenReset() {
    const fixture = TestBed.createComponent(ReopenedFormHost);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const submit = () => {
      el.querySelector('button')?.click();
      fixture.detectChanges();
    };
    const errors = () => el.querySelectorAll('.lpg-field__error').length;
    submit();
    expect(errors()).toBe(1);
    fixture.componentInstance.form.reset();
    fixture.detectChanges();
    return { fixture, submit, errors };
  }

  it('forgets the earlier submit', () => {
    expect(submitEmptyThenReset().errors()).toBe(0);
  });

  it('shows errors again on the next submit', () => {
    const { submit, errors } = submitEmptyThenReset();

    submit();

    expect(errors()).toBe(1);
  });

  it('keeps a field that appears after the reset quiet too', () => {
    const { fixture, submit, errors } = submitEmptyThenReset();

    fixture.componentInstance.showName = true;
    fixture.changeDetectorRef.markForCheck();
    fixture.detectChanges();
    expect(errors()).toBe(0);

    submit();
    expect(errors()).toBe(2);
  });
});

describe('FormFieldComponent', () => {
  function render() {
    const fixture = TestBed.createComponent(HostComponent);
    fixture.detectChanges();
    return fixture;
  }

  it('renders the label, an asterisk for a required control, and the hint', () => {
    const el = render().nativeElement as HTMLElement;
    expect(el.querySelector('label')?.textContent).toContain('First name');
    expect(el.querySelector('.lpg-field__req')).not.toBeNull();
    expect(el.querySelector('.lpg-field__hint')?.textContent).toContain('As on their ID');
  });

  it('hides the error until the control is touched, then shows message + icon', () => {
    const fixture = render();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.lpg-field__error')).toBeNull();

    fixture.componentInstance.ctrl.markAsTouched();
    fixture.detectChanges();

    const err = el.querySelector('.lpg-field__error');
    expect(err?.textContent).toContain('First name is required');
    expect(err?.querySelector('i.pi-exclamation-circle')).not.toBeNull();
    expect(el.querySelector('.lpg-field__hint')).toBeNull();
  });

  it('links the label to the control via `for`', () => {
    const el = render().nativeElement as HTMLElement;
    expect(el.querySelector('label')?.getAttribute('for')).toBe('fn');
  });

  it('falls back to a generic message for an unmapped validator key', () => {
    const fixture = render();
    fixture.componentInstance.ctrl.setValidators([Validators.minLength(5)]);
    fixture.componentInstance.ctrl.setValue('ab');
    fixture.componentInstance.ctrl.markAsDirty();
    fixture.detectChanges();
    expect(
      (fixture.nativeElement as HTMLElement).querySelector('.lpg-field__error')?.textContent,
    ).toContain('too short');
  });

  it('shows every message once the form is submitted, and marks the control invalid', () => {
    const fixture = TestBed.createComponent(FormHostComponent);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.lpg-field__error')).toBeNull();

    (el.querySelector('button') as HTMLButtonElement).click();
    fixture.detectChanges();
    TestBed.tick();

    expect(el.querySelector('.lpg-field__error')?.textContent).toContain('required');
    const input = el.querySelector('#code') as HTMLInputElement;
    expect(input.getAttribute('aria-invalid')).toBe('true');
    expect(input.getAttribute('aria-describedby')).toBe('code-error');
  });

  it('validateForSubmit marks an invalid form touched and reports it', () => {
    const form = new FormGroup({ a: new FormControl('', { validators: [Validators.required] }) });
    expect(validateForSubmit(form)).toBe(false);
    expect(form.controls.a.touched).toBe(true);
    form.controls.a.setValue('x');
    expect(validateForSubmit(form)).toBe(true);
  });
});

/** PrimeNG's select is a <span role="combobox">, which `<label for>` cannot name. */
@Component({
  standalone: true,
  imports: [FormFieldComponent],
  template: `
    <lpg-form-field label="Branch" for="branch_pick">
      <span
        id="branch_pick"
        role="combobox"
        tabindex="0"
        aria-controls="branch_list"
        aria-expanded="false"
        aria-label="Select a branch"
        >Select a branch</span
      >
    </lpg-form-field>
    <lpg-form-field label="Code" for="code_box">
      <input id="code_box" />
    </lpg-form-field>
  `,
})
class MixedControlsComponent {}

describe('FormFieldComponent label association', () => {
  function render() {
    const fixture = TestBed.createComponent(MixedControlsComponent);
    fixture.detectChanges();
    // `afterEveryRender` flips the label once it has seen the control; render again.
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('keeps a real <label for> for an input', () => {
    const el = render();
    const field = el.querySelectorAll('lpg-form-field')[1];
    expect(field.querySelector('label')?.getAttribute('for')).toBe('code_box');
    expect(field.querySelector('input')?.hasAttribute('aria-labelledby')).toBe(false);
  });

  it('names a combobox span by reference instead of pointing a label at it', () => {
    const el = render();
    const field = el.querySelectorAll('lpg-form-field')[0];
    const label = field.querySelector('.lpg-field__label') as HTMLElement;
    expect(field.querySelector('label')).toBeNull();
    expect(label.tagName).toBe('SPAN');
    expect(label.id).toBe('branch_pick-label');
    expect(label.textContent).toContain('Branch');
    expect(field.querySelector('#branch_pick')?.getAttribute('aria-labelledby')).toBe(
      'branch_pick-label',
    );
  });
});
