import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { MessageService } from 'primeng/api';
import { InvoiceTemplateService } from '@lpg/shared/data-access';
import { InvoiceTemplateSettings } from './invoice-template-settings';

interface Internals {
  save(): void;
  preview(kind: 'domestic' | 'business'): void;
  remove(image: 'logo' | 'signature'): void;
  imageUrls(): { logo: string | null };
}

describe('InvoiceTemplateSettings', () => {
  const settings = {
    domestic_layout: 'household',
    business_layout: 'business',
    accent_color: '#0f6b4f',
    show_bank_details: false,
    show_upi_qr: true,
    show_hsn_summary: true,
    logo_url: 'https://files.example/logo.png',
    signature_url: null,
  };

  beforeEach(() => {
    URL.createObjectURL = jest.fn(() => 'blob:preview');
    URL.revokeObjectURL = jest.fn();
  });

  function create() {
    const service = {
      get: jest.fn(() => of(settings)),
      save: jest.fn(() => of(settings)),
      preview: jest.fn(() => of(new Blob(['%PDF']))),
      remove: jest.fn(() => of({ ...settings, logo_url: null })),
      upload: jest.fn(() => of(settings)),
    };
    TestBed.configureTestingModule({
      imports: [InvoiceTemplateSettings],
      providers: [{ provide: InvoiceTemplateService, useValue: service }, MessageService],
    });
    const fixture = TestBed.createComponent(InvoiceTemplateSettings);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    return { fixture, service, component, internals: component as unknown as Internals };
  }

  it('fills the form from the saved template and previews it', () => {
    const { component, service } = create();
    expect(component.form.getRawValue().domestic_layout).toBe('household');
    expect(component.form.pristine).toBe(true);
    expect(service.preview).toHaveBeenCalledWith(
      expect.objectContaining({ accent_color: '#0f6b4f', customer_type: 'domestic' }),
    );
  });

  it('offers the preview in a new tab too', () => {
    const { fixture } = create();
    fixture.detectChanges();
    const link = (fixture.nativeElement as HTMLElement).querySelector('a.template__open');
    expect(link?.getAttribute('href')).toBe('blob:preview');
  });

  it('saves the choices', () => {
    const { component, internals, service } = create();
    component.form.patchValue({ show_upi_qr: false });
    internals.save();
    expect(service.save).toHaveBeenCalledWith(expect.objectContaining({ show_upi_qr: false }));
  });

  it('neither saves nor previews a colour that is not one', () => {
    const { component, internals, service } = create();
    service.preview.mockClear();
    component.form.patchValue({ accent_color: 'blue' });
    internals.save();
    internals.preview('business');
    expect(service.save).not.toHaveBeenCalled();
    expect(service.preview).not.toHaveBeenCalled();
  });

  it('removes the logo', () => {
    const { internals, service } = create();
    internals.remove('logo');
    expect(service.remove).toHaveBeenCalledWith('logo');
    expect(internals.imageUrls().logo).toBeNull();
  });
});
