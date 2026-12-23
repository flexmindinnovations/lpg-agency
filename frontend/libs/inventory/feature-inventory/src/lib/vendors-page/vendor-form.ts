import type { AbstractControl, ValidationErrors, ValidatorFn } from '@angular/forms';
import type { VendorRequest, VendorResponse } from '@lpg/shared/data-access';

/** The OMCs a vendor can belong to; the server accepts exactly these four. */
export const OMC_OPTIONS = [
  { label: 'IOCL (Indane)', value: 'iocl' },
  { label: 'BPCL (Bharatgas)', value: 'bpcl' },
  { label: 'HPCL (HP Gas)', value: 'hpcl' },
  { label: 'Supergas (SHV Energy)', value: 'supergas' },
  { label: 'Other', value: 'other' },
] as const;

export type OmcCode = (typeof OMC_OPTIONS)[number]['value'];

export function omcLabel(code: string): string {
  return OMC_OPTIONS.find((option) => option.value === code)?.label ?? code.toUpperCase();
}

/** GST state and union-territory names, as the server's GST state table spells them. */
export const GST_STATES: readonly string[] = [
  'Andaman and Nicobar Islands',
  'Andhra Pradesh',
  'Arunachal Pradesh',
  'Assam',
  'Bihar',
  'Chandigarh',
  'Chhattisgarh',
  'Dadra and Nagar Haveli and Daman and Diu',
  'Delhi',
  'Goa',
  'Gujarat',
  'Haryana',
  'Himachal Pradesh',
  'Jammu and Kashmir',
  'Jharkhand',
  'Karnataka',
  'Kerala',
  'Ladakh',
  'Lakshadweep',
  'Madhya Pradesh',
  'Maharashtra',
  'Manipur',
  'Meghalaya',
  'Mizoram',
  'Nagaland',
  'Odisha',
  'Puducherry',
  'Punjab',
  'Rajasthan',
  'Sikkim',
  'Tamil Nadu',
  'Telangana',
  'Tripura',
  'Uttar Pradesh',
  'Uttarakhand',
  'West Bengal',
];

/** Spaces and dashes people type in identifiers; the server drops them too. */
function compact(value: string): string {
  return value.replace(/[\s-]/g, '').toUpperCase();
}

/**
 * An optional identifier: blank passes, anything else must match after
 * spaces and dashes are removed. The server stays the authority.
 */
export function optionalIdentifier(pattern: RegExp, message: string): ValidatorFn {
  return (control: AbstractControl): ValidationErrors | null => {
    const value = String(control.value ?? '').trim();
    if (!value) {
      return null;
    }
    return pattern.test(compact(value)) ? null : { identifier: message };
  };
}

export const GSTIN_PATTERN = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;
export const PAN_PATTERN = /^[A-Z]{5}[0-9]{4}[A-Z]$/;
export const IFSC_PATTERN = /^[A-Z]{4}0[A-Z0-9]{6}$/;
export const PINCODE_PATTERN = /^[1-9][0-9]{5}$/;
export const ACCOUNT_PATTERN = /^[0-9]{6,18}$/;

/** Every field of the add and edit form, as typed. */
export interface VendorFormValue {
  name: string;
  omc: OmcCode | '';
  plantCode: string;
  contactPerson: string;
  phone: string;
  email: string;
  addressLine: string;
  city: string;
  state: string;
  pincode: string;
  gstin: string;
  pan: string;
  paymentTerms: string;
  bankName: string;
  bankAccountNumber: string;
  bankIfsc: string;
  notes: string;
}

export const EMPTY_VENDOR_FORM: VendorFormValue = {
  name: '',
  omc: '',
  plantCode: '',
  contactPerson: '',
  phone: '',
  email: '',
  addressLine: '',
  city: '',
  state: '',
  pincode: '',
  gstin: '',
  pan: '',
  paymentTerms: '',
  bankName: '',
  bankAccountNumber: '',
  bankIfsc: '',
  notes: '',
};

function orNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

/** The request the server expects: blanks become `null`, the rest is trimmed. */
export function toVendorRequest(form: VendorFormValue): VendorRequest {
  return {
    name: form.name.trim(),
    omc: form.omc as OmcCode,
    phone: form.phone.trim(),
    plant_code: orNull(form.plantCode),
    contact_person: orNull(form.contactPerson),
    email: orNull(form.email),
    address_line: orNull(form.addressLine),
    city: orNull(form.city),
    state_code: orNull(form.state),
    pincode: orNull(form.pincode),
    gstin: orNull(form.gstin),
    pan: orNull(form.pan),
    payment_terms: orNull(form.paymentTerms),
    bank_name: orNull(form.bankName),
    bank_account_number: orNull(form.bankAccountNumber),
    bank_ifsc: orNull(form.bankIfsc),
    notes: orNull(form.notes),
  };
}

/** A saved vendor as the edit form shows it. */
export function toVendorForm(vendor: VendorResponse): VendorFormValue {
  return {
    name: vendor.name,
    omc: vendor.omc,
    plantCode: vendor.plant_code ?? '',
    contactPerson: vendor.contact_person ?? '',
    phone: vendor.phone,
    email: vendor.email ?? '',
    addressLine: vendor.address_line ?? '',
    city: vendor.city ?? '',
    state: vendor.state_name ?? '',
    pincode: vendor.pincode ?? '',
    gstin: vendor.gstin ?? '',
    pan: vendor.pan ?? '',
    paymentTerms: vendor.payment_terms ?? '',
    bankName: vendor.bank_name ?? '',
    bankAccountNumber: vendor.bank_account_number ?? '',
    bankIfsc: vendor.bank_ifsc ?? '',
    notes: vendor.notes ?? '',
  };
}
