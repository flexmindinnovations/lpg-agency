import { DomSanitizer } from '@angular/platform-browser';
import { safeFrameUrl } from './safe-frame-url';

describe('safeFrameUrl', () => {
  const sanitizer = {
    bypassSecurityTrustResourceUrl: jest.fn((url: string) => ({ trusted: url })),
  } as unknown as DomSanitizer;

  it.each([
    'https://files.example.com/doc.pdf?sig=abc',
    'blob:http://localhost/0d1e3b6c-3f6e-4f1a-9f54-1c3c9f6e0c11',
    '/api/v1/files/x.pdf',
    `${window.location.origin}/api/v1/files/x.pdf`,
  ])('trusts %s', (url) => {
    expect(safeFrameUrl(sanitizer, url)).toEqual({ trusted: url });
  });

  it.each([
    'javascript:alert(1)',
    'JaVaScRiPt:alert(1)',
    'data:text/html,<script>alert(1)</script>',
    'http://evil.example.com/x',
    'file:///etc/passwd',
    '',
    null,
  ])('refuses %s', (url) => {
    expect(safeFrameUrl(sanitizer, url)).toBeNull();
  });
});
