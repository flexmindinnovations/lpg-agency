import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  input,
  model,
  output,
  signal,
  untracked,
} from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { BreakpointObserver } from '@angular/cdk/layout';
import {
  Router,
  RouterLink,
  RouterLinkActive,
  NavigationCancel,
  NavigationEnd,
  NavigationError,
  ActivatedRoute,
} from '@angular/router';
import { Badge } from 'primeng/badge';
import { Tooltip } from 'primeng/tooltip';
import { Breadcrumb } from 'primeng/breadcrumb';
import type { MenuItem } from 'primeng/api';
import type { NavGroup, NavItem } from './nav-item';
import { ProfileMenuComponent } from '../profile-menu/profile-menu.component';
import { PortalModule } from '@angular/cdk/portal';
import { HeaderPortalService } from './header-portal.service';
import { BreadcrumbService } from './breadcrumb.service';
import { filter } from 'rxjs/operators';
import { map } from 'rxjs/operators';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';

/** Below this the sidebar is an off-canvas menu behind a header button. */
const PHONE_QUERY = '(max-width: 767.98px)';
/** Below this (tablet) the sidebar starts as the icon rail, so grids get the width. */
const COMPACT_QUERY = '(max-width: 1199.98px)';

@Component({
  selector: 'lpg-app-shell',
  standalone: true,
  imports: [
    NgTemplateOutlet,
    RouterLink,
    RouterLinkActive,
    Badge,
    Tooltip,
    ProfileMenuComponent,
    PortalModule,
    Breadcrumb,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  // Escape closes the phone menu (a no-op when it is not open).
  host: { '(document:keydown.escape)': 'closeNav(true)' },
  template: `
    <a class="shell__skip-link" href="#shell-main-content">Skip to main content</a>

    <div
      class="shell"
      [class.shell--collapsed]="rail()"
      [class.shell--phone]="isPhone()"
      [class.shell--opening]="sidebarMotion() === 'opening'"
      [class.shell--closing]="sidebarMotion() === 'closing'"
      [class.shell--nav-open]="isPhone() && navOpen()"
    >
      @if (isPhone() && navOpen()) {
        <!-- Tap-outside target; keyboard users close with Escape or "Close menu". -->
        <button
          type="button"
          class="shell__backdrop"
          tabindex="-1"
          aria-label="Close menu"
          (click)="closeNav()"
        ></button>
      }
      <div
        id="shell-sidebar"
        class="shell__sidebar-wrapper glass"
        [attr.inert]="isPhone() && !navOpen() ? '' : null"
      >
        <nav class="shell__sidebar" aria-label="Main navigation">
          <!-- Brand -->
          <div class="shell__sidebar-header">
            <div class="shell__brand">
              <svg class="shell__brand-mark" viewBox="0 0 24 24" aria-hidden="true">
                <!-- Outer Flame -->
                <path
                  d="M12 2C15 5 19 9 19 14.5C19 18.64 15.86 22 12 22C8.14 22 5 18.64 5 14.5C5 9 9 5 12 2Z"
                  fill="currentColor"
                />
                <!-- Inner Flame -->
                <path
                  d="M12 10C13.5 12 15 13.5 15 15.5C15 17.43 13.66 19 12 19C10.34 19 9 17.43 9 15.5C9 13.5 10.5 12 12 10Z"
                  fill="var(--primitive-color-flame-orange-500, #ff6f12)"
                />
              </svg>
              <span class="shell__brand-name" [attr.aria-hidden]="rail() ? 'true' : null">{{
                brandName()
              }}</span>
            </div>
          </div>

          <!-- Navigation Groups -->
          <ul class="shell__nav-groups">
            <!-- The selected item's fill. It slides between items and clips a second,
                 inert copy of the list drawn in the selected colours, so the text on
                 the fill is always the selected colour and the text off it never is,
                 on every frame of the move. The copy must mirror the list below
                 (same groups, labels and links) so the two line up exactly. -->
            <li class="shell__nav-indicator" aria-hidden="true" inert>
              <ul class="shell__nav-indicator-groups">
                @for (group of navGroups(); track group.label ?? $index) {
                  <li>
                    @if (group.label) {
                      <p class="shell__nav-group-label">{{ group.label }}</p>
                    }
                    <ul class="shell__nav-list">
                      @for (item of group.items; track item.route) {
                        <li>
                          <span class="shell__nav-link">
                            <ng-container
                              [ngTemplateOutlet]="navLinkContent"
                              [ngTemplateOutletContext]="{ $implicit: item }"
                            />
                          </span>
                        </li>
                      }
                    </ul>
                  </li>
                }
              </ul>
            </li>
            @for (group of navGroups(); track group.label ?? $index) {
              <li>
                @if (group.label) {
                  <!-- Always rendered, so the items below never change height or
                       position when the rail toggles; in the rail it reads as a
                       divider line in the same space. -->
                  <p class="shell__nav-group-label" [attr.aria-hidden]="rail() ? 'true' : null">
                    {{ group.label }}
                  </p>
                }
                <ul class="shell__nav-list">
                  @for (item of group.items; track item.route) {
                    <li>
                      <a
                        [routerLink]="item.route"
                        routerLinkActive=""
                        #rla="routerLinkActive"
                        [attr.aria-current]="isNavActive(item, rla.isActive) ? 'page' : null"
                        [routerLinkActiveOptions]="{ exact: !!item.exact }"
                        class="shell__nav-link"
                        [class.is-active]="isNavActive(item, rla.isActive)"
                        (click)="onNavClick($event, item)"
                        pTooltip="{{ rail() ? item.label : '' }}"
                        tooltipPosition="right"
                        [attr.aria-label]="rail() ? item.label : null"
                      >
                        <ng-container
                          [ngTemplateOutlet]="navLinkContent"
                          [ngTemplateOutletContext]="{ $implicit: item }"
                        />
                      </a>
                    </li>
                  }
                </ul>
              </li>
            }
          </ul>

          <!-- What is inside a nav link; shared by the real links and the
               selected-colour copy in the indicator. -->
          <ng-template #navLinkContent let-item>
            <i class="{{ item.icon }}" aria-hidden="true"></i>
            <span class="shell__nav-label" [attr.aria-hidden]="rail() ? 'true' : null">{{
              item.label
            }}</span>
            @if (item.badge) {
              <p-badge
                class="shell__nav-badge"
                [value]="item.badge"
                severity="danger"
                [attr.aria-hidden]="rail() ? 'true' : null"
              />
            }
          </ng-template>

          <!-- Profile Menu in Sidebar Footer -->
          <div class="shell__sidebar-footer">
            <lpg-profile-menu
              class="shell__sidebar-profile"
              [email]="email()"
              [role]="role()"
              [collapsed]="rail()"
              (signOut)="signOut.emit()"
            />
          </div>
        </nav>

        @if (isPhone()) {
          <button
            type="button"
            class="shell__nav-close"
            aria-label="Close menu"
            (click)="closeNav(true)"
          >
            <i class="pi pi-times" aria-hidden="true"></i>
          </button>
        }
        <button
          type="button"
          class="shell__collapse-toggle"
          [attr.aria-expanded]="!rail()"
          [attr.aria-label]="rail() ? 'Expand sidebar' : 'Collapse sidebar'"
          pTooltip="{{ rail() ? 'Expand' : 'Collapse' }} sidebar"
          [tooltipPosition]="rail() ? 'right' : 'bottom'"
          (click)="collapsed.set(!rail())"
        >
          <i
            class="pi"
            [class.pi-chevron-left]="!rail()"
            [class.pi-chevron-right]="rail()"
            aria-hidden="true"
          ></i>
        </button>
      </div>

      <!-- Holds the sidebar's room in the layout at its final width straight away
           (no animation), because the sidebar itself is taken out of the flow
           and animates over the page; see the .shell__sidebar-wrapper rule. -->
      <div class="shell__sidebar-spacer" aria-hidden="true"></div>

      <div class="shell__content" (animationend)="onContentMotionEnd($event)">
        <header class="shell__header glass">
          <button
            type="button"
            class="shell__menu-button"
            aria-controls="shell-sidebar"
            [attr.aria-expanded]="navOpen()"
            aria-label="Open menu"
            (click)="openNav()"
          >
            <i class="pi pi-bars" aria-hidden="true"></i>
          </button>
          <div class="shell__header-spacer">
            <ng-template [cdkPortalOutlet]="headerPortalService.titlePortal()"></ng-template>
          </div>
          <div class="shell__header-actions">
            <!-- Page-specific actions render left of the always-present
                 notification bell, which stays pinned to the far right. -->
            <ng-template [cdkPortalOutlet]="headerPortalService.portal()"></ng-template>
            <ng-content select="[shell-top-right-actions]" />
          </div>
        </header>

        @if (breadcrumbService.items().length > 0 || headerPortalService.actionsPortal()) {
          <div class="shell__breadcrumb-wrapper">
            @if (breadcrumbService.items().length > 0) {
              <p-breadcrumb
                [model]="breadcrumbService.items()"
                [home]="breadcrumbService.home()"
                homeAriaLabel="Home"
                styleClass="shell__breadcrumb"
              />
            }
            <!-- The page's own actions, right-aligned on the breadcrumb row
                 (lpgPageActions) — the same place on every page. -->
            <div class="shell__page-actions">
              <ng-template [cdkPortalOutlet]="headerPortalService.actionsPortal()"></ng-template>
            </div>
          </div>
        }

        <main id="shell-main-content" class="shell__main" tabindex="-1">
          <ng-content />
        </main>
      </div>
    </div>

    @if (signingOut()) {
      <div class="shell__signing-out" role="status" aria-live="polite">
        <i class="pi pi-spin pi-spinner" aria-hidden="true"></i>
        <span>Signing out…</span>
      </div>
    }
  `,
  styles: [
    `
      :host {
        display: block;
        block-size: 100%;
      }

      /* Covers the whole shell from the click until the browser leaves for the
         login page, so the sidebar and page are never seen emptying out. */
      .shell__signing-out {
        position: fixed;
        inset: 0;
        z-index: var(--z-index-modal);
        display: flex;
        align-items: center;
        justify-content: center;
        gap: var(--spacing-sm);
        background: var(--app-canvas);
        color: var(--color-text-secondary);
        font-size: var(--typography-body-font-size);
      }

      .shell__skip-link {
        position: absolute;
        inset-inline-start: -9999px;
        z-index: var(--z-index-tooltip);
        padding: var(--spacing-sm) var(--spacing-md);
        background: var(--color-action-primary);
        color: var(--color-action-primary-text);
        border-radius: var(--radius-md);
        text-decoration: none;
        font-weight: var(--typography-label-font-weight);
        font-size: var(--typography-body-small-font-size);
      }
      .shell__skip-link:focus {
        inset-inline-start: var(--spacing-sm);
        inset-block-start: var(--spacing-sm);
      }

      /* ---- Layout ---- */

      .shell {
        display: flex;
        block-size: 100vh;
        /* Mobile/tablet browsers: 100vh is the viewport *without* the URL
           bar, so the shell was taller than the visible area and the whole
           window scrolled (header gone, sidebar footer cut off). dvh tracks
           the visible area; the window itself never scrolls (styles.css). */
        block-size: 100dvh;
        overflow: hidden;
        position: relative;
      }

      /* ---- Sidebar Wrapper & Sidebar ---- */

      /* Persistent chrome — a solid surface one step up from the page ground,
         separated by a single border. */
      /* Out of the layout flow on purpose. Its width animates, and if the page
         shared a row with it, every frame would re-wrap all the page content.
         Instead the spacer below takes the final width at once (the page
         reflows one time) and the page slides into place with a transform, in
         step with this width (see .shell--opening / --closing). */
      .shell__sidebar-wrapper {
        position: absolute;
        inset-block: 0;
        inset-inline-start: 0;
        display: flex;
        flex-direction: column;
        inline-size: var(--component-app-shell-sidebar-width);
        flex-shrink: 0;
        border-inline-end: var(--border-width) solid var(--glass-border);
        transition: inline-size var(--motion-duration-medium) var(--motion-easing-emphasized);
        z-index: 10;
      }

      .shell--collapsed .shell__sidebar-wrapper {
        inline-size: var(--component-app-shell-sidebar-collapsed-width);
      }

      .shell__sidebar-spacer {
        flex: 0 0 var(--component-app-shell-sidebar-width);
      }

      .shell--collapsed .shell__sidebar-spacer {
        flex-basis: var(--component-app-shell-sidebar-collapsed-width);
      }

      .shell--phone .shell__sidebar-spacer {
        display: none;
      }

      /* The page is laid out at its final width immediately and slides from where
         the sidebar's edge was to where it ends up. Same duration and easing as
         the sidebar's width, so the page's edge stays on the sidebar's edge. */
      @keyframes shell-push-open {
        from {
          transform: translateX(
            calc(
              var(--component-app-shell-sidebar-collapsed-width) - var(
                  --component-app-shell-sidebar-width
                )
            )
          );
        }
      }

      @keyframes shell-push-close {
        from {
          transform: translateX(
            calc(
              var(--component-app-shell-sidebar-width) - var(
                  --component-app-shell-sidebar-collapsed-width
                )
            )
          );
        }
      }

      .shell--opening .shell__content {
        animation: shell-push-open var(--motion-duration-medium) var(--motion-easing-emphasized);
      }

      .shell--closing .shell__content {
        animation: shell-push-close var(--motion-duration-medium) var(--motion-easing-emphasized);
      }

      @media (prefers-reduced-motion: reduce) {
        .shell--opening .shell__content,
        .shell--closing .shell__content {
          animation: none;
        }
      }

      .shell__sidebar {
        display: flex;
        flex-direction: column;
        block-size: 100%;
        overflow: hidden;
      }

      /* ---- Sidebar Header (brand only) ---- */

      .shell__sidebar-header {
        display: flex;
        align-items: center;
        justify-content: flex-start;
        padding: var(--spacing-md);
        padding-block-end: var(--spacing-md);
        /* Same x for the flame in the open sidebar and the rail (it is centred
           in the 64px rail), so it does not slide sideways when toggling. */
        padding-inline-start: 20px;
        flex-shrink: 0;
        block-size: 64px;
        /* The nav list scrolls beneath this header; a divider makes the
           boundary explicit so a half-scrolled item never reads as sitting
           under the logo (QA UR-02). */
        border-block-end: var(--border-width) solid var(--surface-mica-border);
      }

      .shell__brand {
        display: flex;
        align-items: center;
        gap: var(--spacing-sm);
        overflow: hidden;
        min-inline-size: 0;
      }

      .shell__brand-mark {
        inline-size: var(--icon-size-xl);
        block-size: var(--icon-size-xl);
        flex-shrink: 0;
        /* The brand mark keeps its own flame identity regardless of the
           palette (Phase 29 decision) — not tied to --color-action-primary,
           which is now blue. */
        color: var(--primitive-color-flame-orange-500);
      }

      .shell__brand-name {
        font-size: 15px;
        font-weight: 700;
        letter-spacing: -0.02em;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: clip;
        color: var(--color-text-primary);
      }

      /* Text reveal. Opening: the text is there from the first frame and the
         sidebar's edge uncovers it letter by letter as it widens (the link and
         the header clip it). Closing: it goes straight away, with a very quick
         fade, rather than waiting for the sidebar to finish shrinking. */
      .shell--collapsed .shell__brand-name {
        opacity: 0;
        transition: opacity calc(var(--motion-duration-small) / 3) var(--motion-easing-standard);
      }

      /* ---- Floating Collapse Toggle ---- */

      .shell__collapse-toggle {
        position: absolute;
        inset-inline-end: -12px;
        inset-block-start: 20px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        inline-size: 24px;
        block-size: 24px;
        border: var(--border-width) solid var(--color-border-strong);
        background: var(--color-surface-overlay);
        color: var(--color-text-secondary);
        border-radius: 50%;
        cursor: pointer;
        z-index: 20;
        /* No shadow: the sidebar and cards are flat (ADR-082); the border marks
           the button. */
        transition:
          background-color var(--motion-duration-small) var(--motion-easing-standard),
          color var(--motion-duration-small) var(--motion-easing-standard),
          border-color var(--motion-duration-small) var(--motion-easing-standard);
      }

      .shell__collapse-toggle:hover {
        background: var(--color-surface-overlay);
        color: var(--color-text-primary);
        border-color: var(--color-border-strong);
      }

      /* ---- Sidebar Footer ---- */

      .shell__sidebar-footer {
        display: flex;
        align-items: center;
        gap: var(--spacing-sm);
        padding: var(--spacing-sm);
        border-block-start: var(--border-width) solid var(--color-border-default);
      }

      /* One fixed height (the open sidebar's, avatar plus name) so the footer does
         not grow or shrink under the nav when the rail toggles. */
      .shell__sidebar-footer {
        box-sizing: border-box;
        block-size: 72px;
        flex-shrink: 0;
      }

      .shell--collapsed .shell__sidebar-footer {
        flex-direction: column;
        justify-content: center;
      }

      .shell__sidebar-profile {
        flex: 1;
        min-inline-size: 0;
      }

      .shell__collapse-toggle i {
        font-size: 10px;
      }

      /* ---- Navigation ---- */

      .shell__nav-groups {
        /* Selected item: the theme's highlight pair (solid brand blue with
           white text; each theme and high contrast define its own pair and
           their contrast is checked in the tokens). */
        --shell-nav-active-bg: var(--color-highlight-background);
        --shell-nav-active-fg: var(--color-highlight-color);
        position: relative;
        isolation: isolate;
        list-style: none;
        margin: 0;
        padding: 0 var(--spacing-sm) var(--spacing-md);
        display: flex;
        flex-direction: column;
        gap: var(--spacing-md);
        flex: 1;
        /* Without this, a flex:1 column item won't shrink below its content
           size, so overflow-y:auto below would never actually kick in —
           the item would just grow and push the sidebar itself to overflow
           instead of scrolling internally. */
        min-block-size: 0;
        overflow-y: auto;
        overflow-x: hidden;
        padding-block-start: var(--spacing-md);
        /* Flush to the sidebar's left edge: the selected item runs out to it
           (Gmail), so only the right side keeps a gutter. */
        padding-inline-start: 0;
        scroll-padding-block: var(--spacing-md);
        overscroll-behavior: contain;
      }

      /* No scrollbar in either mode (the list still scrolls). A bar shows only
         in the open sidebar, so toggling added or removed ~10px of width on the
         first frame and the selected item stepped before it animated. */
      .shell__nav-groups {
        scrollbar-width: none;
      }

      .shell__nav-groups::-webkit-scrollbar {
        display: none;
      }

      .shell__nav-group-label {
        position: relative;
        margin: 0 0 var(--spacing-xs);
        padding-inline: calc(var(--spacing-sm) + 16px) var(--spacing-sm);
        white-space: nowrap;
        overflow: hidden;
        font-size: 11px;
        font-weight: var(--typography-label-font-weight);
        color: var(--color-text-secondary);
        text-transform: uppercase;
        letter-spacing: 0.06em;
        /* Full secondary colour, no opacity: at 0.7 the labels were 2.66:1
           (light) and 3.16:1 (dark) — QA DA-23/DO-35. */
      }

      /* In the rail the label text is invisible and a thin line takes its place,
         in the same space, so nothing below it moves. */
      .shell__nav-group-label::after {
        content: '';
        position: absolute;
        inset-inline: var(--spacing-md) var(--spacing-sm);
        inset-block-start: 50%;
        block-size: var(--border-width);
        background: var(--color-border-default);
        opacity: 0;
      }

      /* Same as the item text: on closing the heading text goes straight away
         and the divider takes its place. */
      .shell--collapsed .shell__nav-group-label {
        color: transparent;
        transition: color calc(var(--motion-duration-small) / 3) var(--motion-easing-standard);
      }

      .shell--collapsed .shell__nav-group-label::after {
        opacity: 1;
        transition: opacity calc(var(--motion-duration-small) / 3) var(--motion-easing-standard);
      }

      .shell__nav-list {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 1px;
      }

      .shell__nav-link {
        display: flex;
        align-items: center;
        gap: var(--spacing-sm);
        /* The icon stays at the same x in the open sidebar and the rail (centred
           in the 64px rail), so it never slides sideways when toggling. */
        padding: 8px 16px;
        /* Gmail-style: the hover and the selected fill run flush to the
           sidebar's left edge and are rounded only on the right. */
        border-radius: 0 var(--radius-full) var(--radius-full) 0;
        color: var(--color-text-secondary);
        text-decoration: none;
        white-space: nowrap;
        overflow: hidden;
        font-size: var(--typography-body-small-font-size);
        font-weight: 400;
        transition:
          background-color var(--motion-duration-small) var(--motion-easing-standard),
          color var(--motion-duration-small) var(--motion-easing-standard);
      }

      @media (prefers-reduced-motion: reduce) {
        .shell__nav-link {
          transition: none;
        }
      }

      .shell__nav-link i {
        font-size: var(--icon-size-md); /* 18px — doc §12 nav icon size */
        flex-shrink: 0;
        inline-size: 1.5rem;
        text-align: center;
        opacity: 0.7;
        transition: opacity var(--motion-duration-small) var(--motion-easing-standard);
      }

      .shell__nav-link:focus-visible,
      .shell__collapse-toggle:focus-visible,
      .shell__menu-button:focus-visible,
      .shell__nav-close:focus-visible {
        outline: var(--component-focus-ring-width) solid var(--component-focus-ring-color);
        outline-offset: calc(-1 * var(--component-focus-ring-width));
      }

      .shell__nav-link:hover {
        background-color: var(--color-surface-overlay);
        color: var(--color-text-primary);
      }

      .shell__nav-link:hover i {
        opacity: 1;
      }

      /* Active item. Its look is not on the link itself: a link only ever shows
         the unselected colours. The selected fill and the selected text are
         drawn by .shell__nav-indicator, which slides from the old item to the
         new one (see below), so the text and the fill can never be out of step.
         The theme's highlight pair is solid brand blue with white text in dark
         and light, and white with blue text in high contrast. */
      .shell__nav-link.is-active:hover {
        background-color: transparent;
      }

      /* The fill, over the links, clipping a copy of the list in the selected
         colours. Width is plain layout (the same right gutter as the links), so
         it follows the sidebar on every frame of the open/close animation; only
         the vertical position and height come from script (--nav-y, --nav-h),
         and they animate on the compositor. The copy moves the opposite way by
         the same amount, so it stays put under the fill while the fill travels. */
      .shell__nav-indicator {
        --nav-y: 0px;
        --nav-h: 0px;
        position: absolute;
        z-index: 1;
        inset-block-start: 0;
        inset-inline-start: 0;
        inset-inline-end: var(--spacing-sm);
        block-size: var(--nav-h);
        transform: translateY(var(--nav-y));
        overflow: hidden;
        border-radius: 0 var(--radius-full) var(--radius-full) 0;
        background: var(--shell-nav-active-bg);
        color: var(--shell-nav-active-fg);
        opacity: 0;
        pointer-events: none;
        list-style: none;
      }

      .shell__nav-indicator.is-visible {
        opacity: 1;
      }

      /* One duration and curve for the position and the height, so the copy
         and the fill always move together. Quick, with a soft landing. */
      .shell__nav-indicator.is-animated,
      .shell__nav-indicator.is-animated .shell__nav-indicator-groups {
        transition:
          transform var(--motion-duration-small) var(--motion-easing-standard),
          block-size var(--motion-duration-small) var(--motion-easing-standard);
      }

      @media (prefers-reduced-motion: reduce) {
        .shell__nav-indicator.is-animated,
        .shell__nav-indicator.is-animated .shell__nav-indicator-groups {
          transition: none;
        }
      }

      /* Same layout as .shell__nav-groups (padding and gap), so every row of
         the copy sits exactly over its row in the real list. */
      .shell__nav-indicator-groups {
        position: absolute;
        inset-block-start: 0;
        inset-inline: 0;
        transform: translateY(calc(-1 * var(--nav-y)));
        list-style: none;
        margin: 0;
        padding: var(--spacing-md) 0 0;
        display: flex;
        flex-direction: column;
        gap: var(--spacing-md);
      }

      /* A group heading under the fill is drawn in the selected colour too (in
         the rail it is transparent, as the real heading is). */
      .shell:not(.shell--collapsed) .shell__nav-indicator .shell__nav-group-label {
        color: inherit;
      }

      .shell__nav-indicator .shell__nav-link {
        color: inherit;
        font-weight: 700;
      }

      .shell__nav-indicator .shell__nav-link i {
        opacity: 1;
      }

      /* The link under the fill has the keyboard focus, so its own ring is
         covered: draw the ring on the fill instead. */
      .shell__nav-groups:has(.shell__nav-link.is-active:focus-visible) .shell__nav-indicator {
        outline: var(--component-focus-ring-width) solid var(--component-focus-ring-color);
        outline-offset: calc(-1 * var(--component-focus-ring-width));
      }

      /* Never shrinks: while the sidebar's width animates the link just clips
         the text, instead of flashing an ellipsis. Hidden (not removed) in the
         rail so the row keeps the same height. */
      .shell__nav-label {
        flex: 0 0 auto;
      }

      .shell__nav-badge {
        flex: 0 0 auto;
        margin-inline-start: auto;
      }

      /* Gone straight away on closing (see the note on .shell__brand-name). */
      .shell--collapsed .shell__nav-label,
      .shell--collapsed .shell__nav-badge {
        opacity: 0;
        transition: opacity calc(var(--motion-duration-small) / 3) var(--motion-easing-standard);
      }

      /* ---- Collapsed nav ----
         Nothing here changes the size or position of an item: the rail only
         hides the text and badge (above) and the width of the sidebar shrinks. */

      /* ---- Main Content ---- */

      /* Flat solid base — the page ground. */
      .shell__content {
        position: relative;
        display: flex;
        flex-direction: column;
        flex: 1;
        min-inline-size: 0;
        /* Transparent: the page (body background + paper mist) shows through. */
        background: transparent;
      }

      /* ---- Global Header ---- (solid chrome, same surface as the sidebar) */
      .shell__header {
        display: flex;
        align-items: center;
        justify-content: flex-end;
        min-block-size: 64px;
        padding: var(--spacing-xs) var(--spacing-xl);
        border-block-end: var(--border-width) solid var(--glass-border);
        /* The surface comes from the global .glass utility. No transform: on
           Windows a separate layer renders its text softer. */
        flex-shrink: 0;
        gap: var(--spacing-md);
      }

      /* Transparent — the breadcrumb belongs to the content column, not the
         header chrome. */
      .shell__breadcrumb-wrapper {
        display: flex;
        align-items: center;
        flex-wrap: nowrap;
        gap: var(--spacing-sm) var(--spacing-md);
        min-block-size: calc(var(--component-action-height) + 2 * var(--spacing-sm));
        padding: var(--spacing-sm) var(--spacing-xl);
        background: transparent;
      }

      /* The content starts close under the breadcrumb row. */
      .shell__breadcrumb-wrapper + .shell__main {
        padding-block-start: var(--spacing-sm);
      }

      .shell__page-actions {
        display: flex;
        align-items: center;
        justify-content: flex-end;
        flex-wrap: nowrap;
        overflow-x: auto;
        scrollbar-width: none;
        gap: var(--spacing-xs);
        margin-inline-start: auto;
        min-inline-size: 0;
        flex: 1 1 auto;
      }

      .shell__page-actions::-webkit-scrollbar {
        display: none;
      }

      .shell__page-actions:empty {
        display: none;
      }

      :host ::ng-deep .shell__page-actions .p-button {
        white-space: nowrap;
        flex-shrink: 0;
      }

      :host ::ng-deep .shell__breadcrumb {
        flex: 0 0 auto;
        min-inline-size: 0;
        padding: 0;
        background: transparent;
        border: none;
        text-shadow: var(--on-bg-shadow);
        margin-block-end: 0;
        font-size: var(--typography-body-small-font-size);
        /* PrimeNG renders this <nav> with overflow:auto, which clips the
           focus ring on the home icon and every breadcrumb link — a single
           line of text/icons never needs to scroll internally, so this is
           safe. */
        overflow: visible;
      }
      :host ::ng-deep .shell__breadcrumb .p-breadcrumb-list li a,
      :host ::ng-deep .shell__breadcrumb .p-breadcrumb-item-link,
      :host ::ng-deep .shell__breadcrumb .p-breadcrumb-item-icon,
      :host ::ng-deep .shell__breadcrumb .p-breadcrumb-item-label,
      :host ::ng-deep .shell__breadcrumb .p-breadcrumb-separator {
        color: var(--on-bg-text);
      }
      :host ::ng-deep .shell__breadcrumb .p-breadcrumb-list li:last-child .p-breadcrumb-item-label {
        color: var(--on-bg-text);
        font-weight: 600;
      }
      :host ::ng-deep .shell__breadcrumb .p-breadcrumb-list li a {
        text-decoration: none;
      }
      :host ::ng-deep .shell__breadcrumb .p-breadcrumb-list li a:focus-visible {
        outline: 2px solid var(--color-border-focus);
        outline-offset: 2px;
        border-radius: var(--radius-sm);
      }

      /* Holds the portalled page title; min-inline-size:0 lets its one-line
         title/subtitle shrink to an ellipsis instead of wrapping into the
         header actions. */
      .shell__header-spacer {
        flex: 1;
        min-inline-size: 0;
      }

      .shell__header-actions {
        flex-shrink: 0;
      }

      .shell__header-actions {
        display: flex;
        gap: var(--spacing-sm);
        align-items: center;
      }

      .shell__main {
        position: relative;
        flex: 1;
        min-inline-size: 0;
        padding: var(--spacing-lg) var(--spacing-xl);
        overflow-x: hidden;
        overflow-y: auto;
        /* Transparent — the atmospheric base on .shell__content shows through. */
        background: transparent;
      }

      .shell__main:focus,
      .shell__main:focus-visible {
        outline: none;
      }

      /* ---- Phone: off-canvas sidebar (QA DA-20, DO-36) ---- */

      /* The menu button only exists in the phone layout. */
      .shell__menu-button,
      .shell__nav-close {
        display: none;
        align-items: center;
        justify-content: center;
        inline-size: var(--spacing-xl);
        block-size: var(--spacing-xl);
        padding: 0;
        border: var(--border-width) solid transparent;
        border-radius: var(--radius-md);
        background: transparent;
        color: var(--color-text-primary);
        cursor: pointer;
      }

      .shell__menu-button:hover,
      .shell__nav-close:hover {
        background: var(--color-surface-overlay);
      }

      .shell__menu-button i,
      .shell__nav-close i {
        font-size: var(--icon-size-md);
      }

      .shell--phone .shell__menu-button {
        display: inline-flex;
        flex-shrink: 0;
        margin-inline-end: var(--spacing-sm);
      }

      .shell--phone .shell__nav-close {
        display: inline-flex;
        position: absolute;
        inset-block-start: var(--spacing-md);
        inset-inline-end: var(--spacing-sm);
      }

      .shell--phone .shell__collapse-toggle {
        display: none;
      }

      /* Closed by default: off screen, hidden from the tab order (and
         \`inert\` from the template) until the menu button opens it. The
         content column gets the full width. */
      .shell--phone .shell__sidebar-wrapper {
        position: fixed;
        inset-block: 0;
        inset-inline-start: 0;
        inline-size: min(var(--component-app-shell-sidebar-width), 85vw);
        z-index: var(--z-index-drawer);
        transform: translateX(-100%);
        visibility: hidden;
        transition:
          transform var(--motion-duration-medium) var(--motion-easing-emphasized),
          visibility 0s linear var(--motion-duration-medium);
      }

      .shell--phone.shell--nav-open .shell__sidebar-wrapper {
        transform: none;
        visibility: visible;
        box-shadow: var(--elevation-4);
        transition: transform var(--motion-duration-medium) var(--motion-easing-emphasized);
      }

      .shell__backdrop {
        position: fixed;
        inset: 0;
        padding: 0;
        border: 0;
        cursor: default;
        z-index: calc(var(--z-index-drawer) - 1);
        background: color-mix(in srgb, var(--color-surface-base), black 55%);
        opacity: 0.6;
      }

      .shell--phone .shell__header {
        flex-wrap: nowrap;
        padding: var(--spacing-sm) var(--spacing-md);
      }

      .shell--phone .shell__breadcrumb-wrapper {
        padding-inline: var(--spacing-md);
      }

      .shell--phone .shell__main {
        padding: var(--spacing-md);
      }

      /* Tablet: tighter gutters so grids keep their key columns (DA-21). */
      @media (max-width: 1199.98px) {
        .shell__header,
        .shell__breadcrumb-wrapper {
          padding-inline: var(--spacing-lg);
        }

        .shell__main {
          padding-inline: var(--spacing-lg);
        }
      }
    `,
  ],
})
export class AppShellComponent {
  protected readonly router = inject(Router);
  protected readonly headerPortalService = inject(HeaderPortalService);
  protected readonly breadcrumbService = inject(BreadcrumbService);
  private readonly activatedRoute = inject(ActivatedRoute);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly breakpoints = inject(BreakpointObserver);

  /** Which way the sidebar is moving, while it moves; drives the page's slide. */
  protected readonly sidebarMotion = signal<'opening' | 'closing' | null>(null);
  private previousRail: boolean | null = null;

  readonly brandName = input('');
  /** Overrides the default brand mark with a PrimeIcon class or literal glyph. */
  readonly brandIcon = input<string | null>(null);
  readonly navGroups = input.required<readonly NavGroup[]>();
  readonly email = input<string | null>(null);
  readonly role = input<string>('');
  /** Shows a full-screen "Signing out…" cover until the page is left. */
  readonly signingOut = input(false);

  readonly collapsed = model(false);

  /** Phone width: the sidebar is an off-canvas menu (closed by default). */
  protected readonly isPhone = toSignal(
    this.breakpoints.observe(PHONE_QUERY).pipe(map((state) => state.matches)),
    { initialValue: false },
  );
  private readonly isCompact = toSignal(
    this.breakpoints.observe(COMPACT_QUERY).pipe(map((state) => state.matches)),
    { initialValue: false },
  );
  /** Whether the phone menu is open. Ignored at tablet/desktop widths. */
  readonly navOpen = signal(false);
  /** The item just clicked, lit at once while the router is still loading its
   *  page (a lazy chunk, guards). Cleared when the navigation settles. */
  private readonly pendingRoute = signal<string | null>(null);
  /** Nav highlight and scroll work waiting for `scheduleNavMeasure`. */
  private indicatorRequest: { animate: boolean } | null = null;
  private revealRequested = false;
  private navMeasureScheduled = false;
  /** The icon-only rail: collapsed, and never in the phone menu (which shows labels). */
  protected readonly rail = computed(() => !this.isPhone() && this.collapsed());

  readonly signOut = output<void>();
  readonly notificationToggle = output<void>();

  constructor() {
    // Remember which way the sidebar is going, so the page slides with it. Not
    // on first render, and not on the phone menu (that one is an overlay).
    effect(() => {
      const rail = this.rail();
      untracked(() => {
        const previous = this.previousRail;
        this.previousRail = rail;
        if (previous === null || previous === rail || this.isPhone()) return;
        this.sidebarMotion.set(rail ? 'closing' : 'opening');
      });
    });

    // Tablet and narrower start on the icon rail and desktop on the full
    // sidebar; crossing the breakpoint resets it. The user's toggle still
    // wins until the next crossing.
    effect(() => {
      const compact = this.isCompact();
      untracked(() => this.collapsed.set(compact));
    });
    effect(() => {
      if (!this.isPhone()) untracked(() => this.navOpen.set(false));
    });
    // Re-measure the highlight when the rail/full sidebar, the phone menu or
    // the nav itself changes (the sidebar's width animates, so measure again
    // once it settles).
    effect(() => {
      this.rail();
      this.navOpen();
      this.navGroups();
      untracked(() => {
        this.placeIndicator(false);
        setTimeout(() => this.placeIndicator(false), 350);
      });
    });

    this.router.events
      .pipe(
        filter(
          (event) =>
            event instanceof NavigationEnd ||
            event instanceof NavigationCancel ||
            event instanceof NavigationError,
        ),
        takeUntilDestroyed(),
      )
      .subscribe((event) => {
        // Whatever happened, the router now says which page is open.
        this.pendingRoute.set(null);
        if (!(event instanceof NavigationEnd)) {
          this.placeIndicator(true);
          return;
        }
        let route = this.activatedRoute.root;
        let breadcrumbs: MenuItem[] = [];

        // Traverse the active route tree to collect breadcrumbs from data
        while (route.firstChild) {
          route = route.firstChild;
          if (route.snapshot.data['breadcrumbs']) {
            breadcrumbs = route.snapshot.data['breadcrumbs'];
          }
        }

        this.navOpen.set(false);
        this.revealActiveLink();
        this.placeIndicator(true);

        if (breadcrumbs.length > 0) {
          this.breadcrumbService.setItems(breadcrumbs);
        } else {
          this.breadcrumbService.clear();
        }
      });
  }

  protected openNav(): void {
    this.navOpen.set(true);
    // Focus the first link once the menu is visible.
    requestAnimationFrame(() =>
      this.host.nativeElement.querySelector<HTMLElement>('.shell__nav-link')?.focus(),
    );
  }

  /** Close the phone menu; `returnFocus` puts focus back on the menu button. */
  protected closeNav(returnFocus = false): void {
    if (!this.navOpen()) return;
    this.navOpen.set(false);
    if (returnFocus) {
      this.host.nativeElement.querySelector<HTMLElement>('.shell__menu-button')?.focus();
    }
  }

  /**
   * Moves the sliding highlight onto the active nav item. The first
   * placement (and any re-measure after a layout change) jumps; only a real
   * navigation animates, so the fill glides from the old item to the new one.
   */
  protected placeIndicator(animate: boolean): void {
    this.indicatorRequest = { animate: animate || this.indicatorRequest?.animate === true };
    this.scheduleNavMeasure();
  }

  /**
   * Runs the pending highlight and scroll work once, after the browser has
   * laid out and painted the next frame. Reading sizes earlier, in the frame
   * callback, made the browser lay out the whole page while it was still
   * being built (each read cost a full layout on page load), and the page
   * then had to be laid out again. Requests made before it runs share it.
   */
  private scheduleNavMeasure(): void {
    if (this.navMeasureScheduled || typeof requestAnimationFrame !== 'function') return;
    this.navMeasureScheduled = true;
    requestAnimationFrame(() =>
      setTimeout(() => {
        this.navMeasureScheduled = false;
        const reveal = this.revealRequested;
        const indicator = this.indicatorRequest;
        this.revealRequested = false;
        this.indicatorRequest = null;
        if (reveal) this.scrollActiveLinkIntoView();
        if (indicator) this.measureIndicator(indicator.animate);
      }),
    );
  }

  /** Puts the highlight on the active item right now (no frame delay). */
  private measureIndicator(animate: boolean): void {
    const root = this.host.nativeElement;
    const container = root.querySelector<HTMLElement>('.shell__nav-groups');
    const indicator = root.querySelector<HTMLElement>('.shell__nav-indicator');
    const active = root.querySelector<HTMLElement>('.shell__nav-link.is-active');
    if (!container || !indicator) return;
    if (!active || active.offsetParent === null) {
      indicator.classList.remove('is-visible');
      return;
    }
    const c = container.getBoundingClientRect();
    const a = active.getBoundingClientRect();
    // Whole pixels, so the fill's edges stay crisp (the text copy inside it
    // moves by the same amount the other way, so it is not affected).
    const y = Math.round(a.top - c.top + container.scrollTop);
    const wasVisible = indicator.classList.contains('is-visible');
    indicator.classList.toggle('is-animated', animate && wasVisible);
    indicator.style.setProperty('--nav-y', `${y}px`);
    indicator.style.setProperty('--nav-h', `${Math.round(a.height)}px`);
    indicator.classList.add('is-visible');
  }

  protected onContentMotionEnd(event: AnimationEvent): void {
    if (event.target === event.currentTarget) this.sidebarMotion.set(null);
  }

  /** Keep the current page's nav item scrolled into view in a long sidebar. */
  private revealActiveLink(): void {
    this.revealRequested = true;
    this.scheduleNavMeasure();
  }

  private scrollActiveLinkIntoView(): void {
    const container = this.host.nativeElement.querySelector<HTMLElement>('.shell__nav-groups');
    const active = this.host.nativeElement.querySelector<HTMLElement>('.shell__nav-link.is-active');
    if (!container || !active) return;
    const cRect = container.getBoundingClientRect();
    const aRect = active.getBoundingClientRect();
    // Only scroll if the active item is currently outside the visible sidebar viewport
    if (aRect.top < cRect.top || aRect.bottom > cRect.bottom) {
      active.scrollIntoView?.({ block: 'nearest' });
    }
  }

  /** Lights the clicked item immediately, before the page has finished loading. */
  protected onNavClick(event: MouseEvent, item: NavItem): void {
    const plain = event.button === 0 && !event.ctrlKey && !event.metaKey && !event.shiftKey;
    if (!plain || event.defaultPrevented) return;
    this.pendingRoute.set(item.route);
    this.placeIndicator(true);
  }

  protected isNavActive(item: NavItem, routerActive: boolean): boolean {
    const pending = this.pendingRoute();
    if (pending !== null) return pending === item.route;
    return routerActive || this.isAliasActive(item, this.router.url);
  }

  protected isAliasActive(item: NavItem, currentUrl: string): boolean {
    if (!item.aliases) return false;
    return item.aliases.some((alias) => currentUrl.startsWith(alias));
  }
}
