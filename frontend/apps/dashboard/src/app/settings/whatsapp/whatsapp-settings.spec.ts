import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { ConfirmationService, MessageService } from 'primeng/api';
import { WhatsAppSettingsService } from '@lpg/shared/data-access';
import { WhatsAppSettings } from './whatsapp-settings';

describe('WhatsAppSettings', () => {
  const none = { configured: false, source: 'none' as const };
  const saved = {
    configured: true,
    source: 'agency' as const,
    enabled: true,
    phone_number_id: '104857392011',
    waba_id: '',
    has_access_token: true,
    has_app_secret: true,
    verify_token: 'verify-abc',
    webhook_path: '/api/v1/webhooks/whatsapp/abc',
  };

  function create(initial: object = none) {
    const service = {
      get: jest.fn(() => of(initial)),
      save: jest.fn(() => of(saved)),
      remove: jest.fn(() => of(undefined)),
      rotateWebhook: jest.fn(() => of(saved)),
      test: jest.fn(() => of({ ok: true, message: 'Meta accepted this token and number.' })),
    };
    TestBed.configureTestingModule({
      imports: [WhatsAppSettings],
      providers: [
        { provide: WhatsAppSettingsService, useValue: service },
        MessageService,
        ConfirmationService,
      ],
    });
    const fixture = TestBed.createComponent(WhatsAppSettings);
    fixture.detectChanges();
    return { fixture, service, component: fixture.componentInstance };
  }

  const save = (c: WhatsAppSettings) => (c as unknown as { save(): void }).save();

  it('needs the number id, access token and app secret the first time', () => {
    const { component, service } = create();
    save(component);
    expect(component.form.controls.phone_number_id.errors).toHaveProperty('required');
    expect(component.form.controls.access_token.errors).toHaveProperty('required');
    expect(component.form.controls.app_secret.errors).toHaveProperty('required');
    expect(service.save).not.toHaveBeenCalled();
  });

  it('rejects a phone number ID that is not digits', () => {
    const { component, service } = create();
    component.form.patchValue({
      phone_number_id: '+91 98765 43210',
      access_token: 't',
      app_secret: 's',
    });
    component.form.markAsDirty();
    save(component);
    expect(component.form.controls.phone_number_id.errors).toHaveProperty('pattern');
    expect(service.save).not.toHaveBeenCalled();
  });

  it('saves and clears the secret fields afterwards', () => {
    const { component, service } = create();
    component.form.patchValue({
      phone_number_id: ' 104857392011 ',
      access_token: 'EAAGtoken',
      app_secret: 'abcdef',
    });
    component.form.markAsDirty();
    save(component);
    expect(service.save).toHaveBeenCalledWith({
      phone_number_id: '104857392011',
      access_token: 'EAAGtoken',
      app_secret: 'abcdef',
      enabled: true,
    });
    expect(component.form.getRawValue().access_token).toBe('');
  });

  it('lets a saved setup keep its secrets so only the switch changes', () => {
    const { component, service } = create(saved);
    component.form.patchValue({ enabled: false });
    component.form.markAsDirty();
    save(component);
    expect(service.save).toHaveBeenCalledWith({
      phone_number_id: '',
      access_token: '',
      app_secret: '',
      enabled: false,
    });
  });

  it('shows the agency callback URL and verify token for copying', () => {
    const { fixture } = create(saved);
    const text = fixture.nativeElement.textContent;
    expect(text).toContain(`${window.location.origin}/api/v1/webhooks/whatsapp/abc`);
    expect(text).toContain('verify-abc');
  });

  it('never prints a secret field value in the page', () => {
    const { fixture } = create(saved);
    expect(fixture.nativeElement.textContent).not.toContain('EAAGtoken');
  });
});
