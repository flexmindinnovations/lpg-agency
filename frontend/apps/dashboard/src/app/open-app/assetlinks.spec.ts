import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { CUSTOMER_APP_PACKAGE } from './customer-app-link';

/**
 * `public/.well-known/assetlinks.json` is what lets Android open
 * `/app/orders/<id>` in the customer app. A typo turns that off with no error
 * anywhere, so its shape is checked here.
 */
describe('assetlinks.json', () => {
  const file = join(__dirname, '..', '..', '..', 'public', '.well-known', 'assetlinks.json');
  const links = JSON.parse(readFileSync(file, 'utf8')) as {
    relation: string[];
    target: { namespace: string; package_name: string; sha256_cert_fingerprints: string[] };
  }[];

  it("lets the customer app handle this site's links", () => {
    expect(links).toHaveLength(1);
    expect(links[0].relation).toEqual(['delegate_permission/common.handle_all_urls']);
    expect(links[0].target.namespace).toBe('android_app');
    expect(links[0].target.package_name).toBe(CUSTOMER_APP_PACKAGE);
  });

  it('lists signing keys as 32 colon-separated upper-case hex bytes', () => {
    const fingerprints = links[0].target.sha256_cert_fingerprints;
    expect(fingerprints.length).toBeGreaterThan(0);
    for (const fingerprint of fingerprints) {
      expect(fingerprint).toMatch(/^([0-9A-F]{2}:){31}[0-9A-F]{2}$/);
    }
    expect(new Set(fingerprints).size).toBe(fingerprints.length);
  });
});
