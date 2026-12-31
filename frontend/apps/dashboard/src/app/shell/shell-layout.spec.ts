import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { NEVER, Subject, of } from 'rxjs';
import { signal } from '@angular/core';
import { ConfirmationService, MessageService } from 'primeng/api';
import {
  AuthService,
  AuthTokenStore,
  HARD_NAVIGATE,
  WhatsAppUnreadStore,
} from '@lpg/shared/data-access';
import { ShellLayout } from './shell-layout';

describe('ShellLayout', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ShellLayout],
      providers: [provideRouter([]), MessageService, ConfirmationService],
    }).compileComponents();
  });

  it('badges WhatsApp with unread messages and announces a new one', () => {
    const arrived$ = new Subject<{ name: string }>();
    const principal = { permissions: new Set(['whatsapp:read']), role: 'agency_admin' };
    TestBed.overrideProvider(AuthTokenStore, {
      useValue: { principal: () => principal, accessToken: () => null },
    });
    TestBed.overrideProvider(WhatsAppUnreadStore, {
      useValue: { count: signal(3), refresh: jest.fn(), arrived$ },
    });
    const add = jest.spyOn(TestBed.inject(MessageService), 'add');
    const fixture = TestBed.createComponent(ShellLayout);
    const shell = fixture.componentInstance as unknown as {
      navGroups: () => readonly { items: readonly { label: string; badge?: unknown }[] }[];
    };

    const item = shell
      .navGroups()
      .flatMap((group) => group.items)
      .find((i) => i.label === 'WhatsApp');
    expect(item?.badge).toBe(3);
    arrived$.next({ name: 'Meena' });
    expect(add).toHaveBeenCalledWith(expect.objectContaining({ detail: 'From Meena' }));
  });

  it('renders', () => {
    const fixture = TestBed.createComponent(ShellLayout);
    fixture.detectChanges();
    expect(fixture.componentInstance).toBeTruthy();
  });

  it('exposes a skip link as the first focusable element', () => {
    // WCAG 2.2 AA (D-35): keyboard users must be able to bypass navigation.
    const fixture = TestBed.createComponent(ShellLayout);
    fixture.detectChanges();
    const skipLink: HTMLAnchorElement | null =
      fixture.nativeElement.querySelector('.shell__skip-link');
    expect(skipLink).toBeTruthy();
    expect(skipLink?.getAttribute('href')).toBe('#shell-main-content');
  });

  it('marks navigation and main content as landmarks', () => {
    const fixture = TestBed.createComponent(ShellLayout);
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('nav[aria-label="Main navigation"]')).toBeTruthy();
    expect(el.querySelector('main#shell-main-content')).toBeTruthy();
  });

  it('exposes a profile menu whose theme switcher offers all four theme options', () => {
    const fixture = TestBed.createComponent(ShellLayout);
    fixture.detectChanges();
    const trigger: HTMLButtonElement | null =
      fixture.nativeElement.querySelector('.profile-menu__trigger');
    expect(trigger).toBeTruthy();
    trigger?.click();
    fixture.detectChanges();

    // The theme switcher is an inline segmented control — icon-only buttons
    // whose accessible name is on `aria-label`, not visible text.
    const items: NodeListOf<HTMLElement> = document.querySelectorAll('[role="menuitemradio"]');
    const labels = Array.from(items).map((el) => el.getAttribute('aria-label'));
    expect(labels).toEqual(['System', 'Light', 'Dark', 'High contrast']);
  });

  it('signs out to the login page with a full page load, so a stale tab cannot get stuck', () => {
    const hardNavigate = jest.fn();
    const logout = jest.fn().mockReturnValue(of(undefined));
    TestBed.overrideProvider(HARD_NAVIGATE, { useValue: hardNavigate });
    TestBed.overrideProvider(AuthService, { useValue: { principal: () => null, logout } });
    const fixture = TestBed.createComponent(ShellLayout);

    (fixture.componentInstance as unknown as { onSignOut: () => void }).onSignOut();

    expect(logout).toHaveBeenCalledTimes(1);
    expect(hardNavigate).toHaveBeenCalledWith('/login');
  });

  it('covers the shell as soon as sign-out starts, before the request has finished', () => {
    const logout = jest.fn().mockReturnValue(NEVER);
    TestBed.overrideProvider(HARD_NAVIGATE, { useValue: jest.fn() });
    TestBed.overrideProvider(AuthService, { useValue: { principal: () => null, logout } });
    const fixture = TestBed.createComponent(ShellLayout);
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.shell__signing-out')).toBeNull();

    (fixture.componentInstance as unknown as { onSignOut: () => void }).onSignOut();
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('.shell__signing-out')).toBeTruthy();
  });
});
