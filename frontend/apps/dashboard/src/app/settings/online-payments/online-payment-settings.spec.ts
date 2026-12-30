import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { ConfirmationService, MessageService } from 'primeng/api';
import { PaymentGatewayService } from '@lpg/shared/data-access';
import { OnlinePaymentSettings } from './online-payment-settings';

describe('OnlinePaymentSettings', () => {
  const none = { configured: false, source: 'platform' as const };
  const saved = {
    configured: true,
    source: 'agency' as const,
    mode: 'live' as const,
    key_id_masked: 'rzp_live_••••••3456',
    has_key_secret: true,
    has_webhook_secret: false,
    webhook_path: '/api/v1/payments/razorpay/webhook/abc',
  };

  function create(initial: object = none) {
    const service = {
      get: jest.fn(() => of(initial)),
      save: jest.fn(() => of(saved)),
      remove: jest.fn(() => of(undefined)),
      rotateWebhookUrl: jest.fn(() => of(saved)),
      test: jest.fn(() => of({ ok: true, message: 'Razorpay accepted this key.' })),
    };
    TestBed.configureTestingModule({
      imports: [OnlinePaymentSettings],
      providers: [
        { provide: PaymentGatewayService, useValue: service },
        MessageService,
        ConfirmationService,
      ],
    });
    const fixture = TestBed.createComponent(OnlinePaymentSettings);
    fixture.detectChanges();
    return { fixture, service, component: fixture.componentInstance };
  }

  const save = (c: OnlinePaymentSettings) => (c as unknown as { save(): void }).save();

  it('needs both the key id and the key secret the first time', () => {
    const { component, service } = create();
    save(component);
    expect(component.form.controls.key_id.errors).toHaveProperty('required');
    expect(component.form.controls.key_secret.errors).toHaveProperty('required');
    expect(service.save).not.toHaveBeenCalled();
  });

  it('rejects a key id that is not a Razorpay key', () => {
    const { component, service } = create();
    component.form.patchValue({ key_id: 'pk_live_nope', key_secret: 'x' });
    component.form.markAsDirty();
    save(component);
    expect(component.form.controls.key_id.errors).toHaveProperty('pattern');
    expect(service.save).not.toHaveBeenCalled();
  });

  it('saves the key and clears the secret fields afterwards', () => {
    const { component, service } = create();
    component.form.patchValue({ key_id: ' rzp_live_AbCdEf123456 ', key_secret: 's3cret' });
    component.form.markAsDirty();
    save(component);
    expect(service.save).toHaveBeenCalledWith({
      key_id: 'rzp_live_AbCdEf123456',
      key_secret: 's3cret',
      webhook_secret: '',
    });
    expect(component.form.getRawValue().key_secret).toBe('');
  });

  it('lets a saved key be left blank so only a webhook secret changes', () => {
    const { component, service } = create(saved);
    component.form.patchValue({ webhook_secret: 'whsec' });
    component.form.markAsDirty();
    save(component);
    expect(service.save).toHaveBeenCalledWith({
      key_id: '',
      key_secret: '',
      webhook_secret: 'whsec',
    });
  });

  describe('the webhook warning', () => {
    const text = (fixture: { nativeElement: unknown }) =>
      (fixture.nativeElement as HTMLElement).textContent ?? '';
    const top = (fixture: { nativeElement: unknown }) =>
      (fixture.nativeElement as HTMLElement).querySelector('[data-testid="webhook-warning"]');

    it('is shown at the top, and again by the webhook steps, until a webhook secret is saved', () => {
      const { fixture } = create(saved);

      expect(top(fixture)?.textContent).toContain('Payments will not update on their own yet');
      expect(top(fixture)?.textContent).toContain('WhatsApp link');
      expect(text(fixture)).toContain('No webhook secret saved yet');
    });

    it('says what goes wrong in plain words', () => {
      const { fixture } = create(saved);

      expect(text(fixture)).toContain("customer's app is still open");
      expect(text(fixture)).toContain('stays unpaid in your records');
    });

    it('says the webhook secret is made up by the agency, not given by Razorpay', () => {
      const { fixture } = create(saved);

      expect(text(fixture)).toContain('Razorpay does not give you this one');
      expect(text(fixture)).toContain(
        'Razorpay does not give you one. Make up any long random text',
      );
      expect(text(fixture)).toContain('secret you made up');
    });

    it('asks for all four events, including payment.failed, so a failed try is recorded', () => {
      const { fixture } = create(saved);

      for (const event of [
        'payment_link.paid',
        'payment_link.expired',
        'payment_link.cancelled',
        'payment.failed',
      ]) {
        expect(text(fixture)).toContain(event);
      }
      expect(text(fixture)).toContain('Webhooks set up before this need that fourth box ticked');
    });

    it('tells a first-time visitor that Test connection and the webhook address come after saving', () => {
      const { fixture } = create();

      expect(text(fixture)).toContain('After you save, the Test connection button');
    });

    it('goes away once a webhook secret is saved', () => {
      const { fixture } = create({ ...saved, has_webhook_secret: true });

      expect(top(fixture)).toBeNull();
      expect(text(fixture)).not.toContain('No webhook secret saved yet');
    });

    it('is not shown before a key is saved, when there is no webhook yet', () => {
      const { fixture } = create();

      expect(top(fixture)).toBeNull();
    });
  });

  it('shows the agency webhook address on this site', () => {
    const { fixture } = create(saved);
    expect(fixture.nativeElement.textContent).toContain(
      `${window.location.origin}/api/v1/payments/razorpay/webhook/abc`,
    );
  });

  it('never prints a secret field value in the page', () => {
    const { fixture } = create(saved);
    expect(fixture.nativeElement.textContent).not.toContain('s3cret');
  });
});
