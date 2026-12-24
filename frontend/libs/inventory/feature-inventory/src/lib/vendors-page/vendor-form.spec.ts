import { FormControl, NonNullableFormBuilder } from '@angular/forms';
import { TestBed } from '@angular/core/testing';
import type { VendorResponse } from '@lpg/shared/data-access';
import {
  EMPTY_VENDOR_FORM,
  buildVendorForm,
  flattenVendorForm,
  maskAccountNumber,
  nestVendorForm,
  GSTIN_PATTERN,
  IFSC_PATTERN,
  PAN_PATTERN,
  omcLabel,
  optionalIdentifier,
  toVendorForm,
  toVendorRequest,
} from './vendor-form';

describe('vendor form', () => {
  describe('optionalIdentifier', () => {
    const gstin = optionalIdentifier(GSTIN_PATTERN, 'Enter a valid GSTIN.');

    it('lets a blank value through, since the field is optional', () => {
      expect(gstin(new FormControl(''))).toBeNull();
      expect(gstin(new FormControl('   '))).toBeNull();
    });

    it('accepts a real GSTIN however it was typed', () => {
      expect(gstin(new FormControl('27AAPFU0939F1ZV'))).toBeNull();
      expect(gstin(new FormControl('27aapfu 0939-f1zv'))).toBeNull();
    });

    it('explains what is wrong with an invalid one', () => {
      expect(gstin(new FormControl('NOT-A-GSTIN'))).toEqual({ identifier: 'Enter a valid GSTIN.' });
    });

    it('checks PAN and IFSC shapes', () => {
      const pan = optionalIdentifier(PAN_PATTERN, 'bad pan');
      const ifsc = optionalIdentifier(IFSC_PATTERN, 'bad ifsc');
      expect(pan(new FormControl('AAPFU0939F'))).toBeNull();
      expect(pan(new FormControl('AAPFU0939'))).not.toBeNull();
      expect(ifsc(new FormControl('hdfc0001234'))).toBeNull();
      expect(ifsc(new FormControl('HDFC1001234'))).not.toBeNull();
    });
  });

  describe('toVendorRequest', () => {
    it('trims text and turns blanks into null', () => {
      const request = toVendorRequest({
        ...EMPTY_VENDOR_FORM,
        name: '  IOCL Taloja  ',
        omc: 'iocl',
        phone: ' 98765 43210 ',
        city: '   ',
        gstin: '27AAPFU0939F1ZV',
        state: 'Maharashtra',
      });

      expect(request).toEqual({
        name: 'IOCL Taloja',
        omc: 'iocl',
        phone: '98765 43210',
        plant_code: null,
        contact_person: null,
        email: null,
        address_line: null,
        city: null,
        state_code: 'Maharashtra',
        pincode: null,
        gstin: '27AAPFU0939F1ZV',
        pan: null,
        payment_terms: null,
        bank_name: null,
        bank_account_number: null,
        bank_ifsc: null,
        notes: null,
      });
    });
  });

  describe('toVendorForm', () => {
    const vendor = {
      id: 'v-1',
      name: 'BPCL Uran',
      omc: 'bpcl',
      phone: '+919876543210',
      state_code: '27',
      state_name: 'Maharashtra',
      bank_account_number: '123456789012',
      bank_account_masked: '••••9012',
      is_active: true,
      city: null,
    } as VendorResponse;

    it('fills the form from a saved vendor, using the state name the form offers', () => {
      const form = toVendorForm(vendor);

      expect(form.name).toBe('BPCL Uran');
      expect(form.omc).toBe('bpcl');
      expect(form.state).toBe('Maharashtra');
      expect(form.bankAccountNumber).toBe('123456789012');
      expect(form.city).toBe('');
    });

    it('round-trips through the request unchanged', () => {
      const request = toVendorRequest(toVendorForm(vendor));

      expect(request.name).toBe('BPCL Uran');
      expect(request.city).toBeNull();
      expect(request.state_code).toBe('Maharashtra');
    });
  });

  it('labels an OMC for people, and falls back to the code', () => {
    expect(omcLabel('iocl')).toBe('IOCL (Indane)');
    expect(omcLabel('xyz')).toBe('XYZ');
  });

  describe('the step groups', () => {
    const build = () => buildVendorForm(TestBed.inject(NonNullableFormBuilder));

    it('checks each step on its own: Supplier needs a name and an OMC, Contact a phone', () => {
      const form = build();
      expect(form.controls.supplier.valid).toBe(false);
      expect(form.controls.contact.valid).toBe(false);
      expect(form.controls.tax.valid).toBe(true);

      form.controls.supplier.patchValue({ name: 'IOCL Taloja', omc: 'iocl' });
      form.controls.contact.patchValue({ phone: '98765 43210' });

      expect(form.controls.supplier.valid).toBe(true);
      expect(form.controls.contact.valid).toBe(true);
      expect(form.valid).toBe(true);
    });

    it('keeps the optional identifiers checked on their step', () => {
      const form = build();
      form.controls.tax.patchValue({ gstin: 'BAD', pan: 'BAD', bankIfsc: 'BAD' });
      form.controls.contact.patchValue({ pincode: '12' });

      expect(form.controls.tax.controls.gstin.hasError('identifier')).toBe(true);
      expect(form.controls.tax.controls.pan.hasError('identifier')).toBe(true);
      expect(form.controls.tax.controls.bankIfsc.hasError('identifier')).toBe(true);
      expect(form.controls.contact.controls.pincode.hasError('identifier')).toBe(true);
      expect(form.controls.tax.valid).toBe(false);
    });

    it('flattens to the record the request is built from, and nests it back', () => {
      const value = {
        ...EMPTY_VENDOR_FORM,
        name: 'BPCL Uran',
        omc: 'bpcl' as const,
        phone: '98765 43210',
        city: 'Raigad',
        gstin: '27AAPFU0939F1ZV',
        notes: 'Gate 2',
      };
      const form = build();
      form.reset(nestVendorForm(value));

      expect(flattenVendorForm(form.getRawValue())).toEqual(value);
    });
  });

  it('shows only the last four digits of an account number on the Review step', () => {
    expect(maskAccountNumber('1234 5678 9012')).toBe('••••9012');
    expect(maskAccountNumber('')).toBe('');
  });
});
