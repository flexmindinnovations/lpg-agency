import { definePreset } from '@primeuix/themes';
import auraBase from '@primeuix/themes/aura/base';
import avatar from '@primeuix/themes/aura/avatar';
import badge from '@primeuix/themes/aura/badge';
import breadcrumb from '@primeuix/themes/aura/breadcrumb';
import button from '@primeuix/themes/aura/button';
import checkbox from '@primeuix/themes/aura/checkbox';
import confirmdialog from '@primeuix/themes/aura/confirmdialog';
import datepicker from '@primeuix/themes/aura/datepicker';
import dialog from '@primeuix/themes/aura/dialog';
import drawer from '@primeuix/themes/aura/drawer';
import fieldset from '@primeuix/themes/aura/fieldset';
import iconfield from '@primeuix/themes/aura/iconfield';
import inputgroup from '@primeuix/themes/aura/inputgroup';
import inputnumber from '@primeuix/themes/aura/inputnumber';
import inputtext from '@primeuix/themes/aura/inputtext';
import message from '@primeuix/themes/aura/message';
import overlaybadge from '@primeuix/themes/aura/overlaybadge';
import password from '@primeuix/themes/aura/password';
import popover from '@primeuix/themes/aura/popover';
import ripple from '@primeuix/themes/aura/ripple';
import select from '@primeuix/themes/aura/select';
import stepper from '@primeuix/themes/aura/stepper';
import tabs from '@primeuix/themes/aura/tabs';
import tag from '@primeuix/themes/aura/tag';
import textarea from '@primeuix/themes/aura/textarea';
import toast from '@primeuix/themes/aura/toast';
import toggleswitch from '@primeuix/themes/aura/toggleswitch';
import tooltip from '@primeuix/themes/aura/tooltip';
import virtualscroller from '@primeuix/themes/aura/virtualscroller';

/**
 * Aura with only the components the dashboard renders.
 *
 * `@primeuix/themes/aura` carries design tokens for about 100 components,
 * and the preset loads at start-up, so all of them were in the initial
 * bundle (129 kB) although the dashboard uses fewer than 30. A component
 * without tokens here renders unstyled, so when you import a new PrimeNG
 * component, add its Aura tokens to this list. `ui-conventions.spec.ts`
 * fails if a `primeng/*` import has no tokens here. Ripple and
 * virtualscroller are not imported directly: buttons and selects use them.
 */
const AuraForDashboard = {
  ...auraBase,
  components: {
    avatar,
    badge,
    breadcrumb,
    button,
    checkbox,
    confirmdialog,
    datepicker,
    dialog,
    drawer,
    fieldset,
    iconfield,
    inputgroup,
    inputnumber,
    inputtext,
    message,
    overlaybadge,
    password,
    popover,
    ripple,
    select,
    stepper,
    tabs,
    tag,
    textarea,
    toast,
    toggleswitch,
    tooltip,
    virtualscroller,
  },
};

/**
 * PrimeNG's design-token preset (ADR-028, ADR-020 amendment).
 *
 * Every value below is `var(--token-name)` or a `color-mix()` derived from
 * one — never a literal hex/px value. That is the entire integration
 * strategy: PrimeNG's own CSS custom properties (`--p-*`) are bound to
 * *our* custom properties (`--color-*`, `--spacing-*`, `--radius-*`,
 * `--component-*`, `--primitive-*`), which `tokens.css` already themes per
 * `[data-theme="dark"|"high-contrast"]`. PrimeNG never needs to know a
 * third theme exists — it renders whatever our cascade resolves for
 * whichever `--color-*` custom property it was pointed at.
 *
 * `definePreset(AuraForDashboard, {...})` deep-merges onto Aura's preset, so
 * anything not listed here keeps Aura's own default (used for internal,
 * non-brand-critical shading only — see `tokenScale()` below for why even
 * those mostly end up token-derived too).
 */

/**
 * Synthesizes a Tailwind-shaped 50–950 tint/shade scale from a single
 * token, via CSS's native `color-mix()`. PrimeUIX's base preset expects a
 * full numeric scale for several palette-shaped tokens (`primary`, and the
 * `red`/`green`/`yellow`/`blue` primitives severity components read from) —
 * hand-authoring 11 hex values per colour would be exactly the "second,
 * independent design system" this integration must avoid. Deriving every
 * shade from the one real token instead means there is still only one
 * source of truth; PrimeNG components that need a lighter/darker variant
 * (a hover background, a subtle highlight) get one that is provably related
 * to the token, not a coincidentally-similar Aura default.
 */
function tokenScale(tokenVar: string): Record<number, string> {
  const v = `var(${tokenVar})`;
  return {
    50: `color-mix(in srgb, ${v}, white 95%)`,
    100: `color-mix(in srgb, ${v}, white 90%)`,
    200: `color-mix(in srgb, ${v}, white 75%)`,
    300: `color-mix(in srgb, ${v}, white 55%)`,
    400: `color-mix(in srgb, ${v}, white 30%)`,
    500: v,
    600: `color-mix(in srgb, ${v}, black 12%)`,
    700: `color-mix(in srgb, ${v}, black 28%)`,
    800: `color-mix(in srgb, ${v}, black 44%)`,
    900: `color-mix(in srgb, ${v}, black 60%)`,
    950: `color-mix(in srgb, ${v}, black 75%)`,
  };
}

export const LpgPrimeNgPreset = definePreset(AuraForDashboard, {
  primitive: {
    borderRadius: {
      none: 'var(--primitive-radius-none)',
      xs: 'var(--primitive-radius-sm)',
      sm: 'var(--primitive-radius-sm)',
      md: 'var(--primitive-radius-md)',
      lg: 'var(--primitive-radius-lg)',
      xl: 'var(--primitive-radius-lg)',
    },
    // Severity colours (Toast, Message, Tag, Badge, ProgressBar, ...) read
    // from these primitive scales rather than a dedicated semantic block —
    // that is PrimeUIX's own architecture, not a choice made here. Deriving
    // them from our status tokens is what makes every severity-aware
    // component automatically theme-token-correct without per-component
    // overrides.
    blue: tokenScale('--color-status-info'),
    green: tokenScale('--color-status-success'),
    red: tokenScale('--color-status-danger'),
    yellow: tokenScale('--color-status-warning'),
    amber: tokenScale('--color-status-warning'),
  },
  semantic: {
    focusRing: {
      width: 'var(--component-focus-ring-width)',
      style: 'solid',
      color: 'var(--component-focus-ring-color)',
      offset: 'var(--component-focus-ring-offset)',
      shadow: 'none',
    },
    disabledOpacity: 'var(--opacity-disabled)',
    iconSize: '1rem',
    // Ties every PrimeNG transition to the same reduced-motion-aware token
    // the rest of the app uses (`tokens.css`'s `@media (prefers-reduced-motion:
    // reduce)` block collapses this to near-zero) — Aura's own default is a
    // flat, unconditional `0.2s` that never respects that preference.
    transitionDuration: 'var(--motion-duration-small)',
    primary: {
      ...tokenScale('--color-action-primary'),
      color: 'var(--color-action-primary)',
      contrastColor: 'var(--color-action-primary-text)',
      hoverColor: 'var(--color-action-primary-hover)',
      activeColor: 'var(--color-action-primary-hover)',
    },
    formField: {
      paddingX: 'var(--spacing-sm)',
      paddingY: 'var(--spacing-xs)',
      borderRadius: 'var(--radius-md)',
      focusRing: {
        width: 'var(--component-focus-ring-width)',
        style: 'solid',
        color: 'var(--component-focus-ring-color)',
        offset: 'var(--component-focus-ring-offset)',
        shadow: 'none',
      },
      // Inset "well": the page-ground colour, so on a raised card / drawer /
      // dialog the field reads as recessed. A strong border carries it when
      // it sits flush on the page (filters).
      background: 'var(--field-bg)',
      disabledBackground: 'var(--field-bg-disabled)',
      filledBackground: 'var(--field-bg)',
      filledHoverBackground: 'var(--field-bg)',
      filledFocusBackground: 'var(--field-bg)',
      borderColor: 'var(--color-border-strong)',
      hoverBorderColor: 'var(--color-border-strong)',
      focusBorderColor: 'var(--color-action-primary)',
      invalidBorderColor: 'var(--color-status-danger)',
      color: 'var(--color-text-primary)',
      disabledColor: 'var(--color-text-disabled)',
      placeholderColor: 'var(--color-text-placeholder)',
      invalidPlaceholderColor: 'var(--color-status-danger)',
      floatLabelColor: 'var(--color-text-secondary)',
      floatLabelFocusColor: 'var(--color-action-primary)',
      floatLabelActiveColor: 'var(--color-text-secondary)',
      floatLabelInvalidColor: 'var(--color-status-danger)',
      iconColor: 'var(--color-text-secondary)',
    },
    content: {
      borderRadius: 'var(--radius-md)',
      background: 'var(--color-surface-base)',
      hoverBackground: 'var(--color-surface-overlay)',
      borderColor: 'var(--color-border-default)',
      color: 'var(--color-text-primary)',
      hoverColor: 'var(--color-text-primary)',
    },
    // Menu/Tree/Breadcrumb read hover/active item background from here, not
    // from `content` — Aura's own default points it at a raw surface
    // primitive (`{surface.100}`/`{surface.800}`) rather than a semantic
    // token, which would have been the one silent gap in an otherwise fully
    // token-driven preset.
    navigation: {
      item: {
        focusBackground: 'var(--color-surface-overlay)',
        activeBackground: 'var(--color-surface-overlay)',
      },
    },
    // Dropdown options (Select, MultiSelect, Listbox, AutoComplete) read hover
    // and active states from here. Aura's base preset points focusBackground at
    // `{surface.100}`/`{surface.800}` which on light surfaces matches
    // `--color-surface-overlay` (#f3f4f6 vs #f1f5f9), rendering hover invisible.
    // A 10% text-primary tint provides a crisp, WCAG AAA-compliant hover
    // highlight on both light and dark dropdown surfaces without clashing with
    // the primary-hue highlight on selected options.
    list: {
      option: {
        focusBackground: 'color-mix(in srgb, var(--color-text-primary), transparent 90%)',
        selectedFocusBackground: 'color-mix(in srgb, var(--color-action-primary), transparent 76%)',
        color: 'var(--color-text-primary)',
        focusColor: 'var(--color-text-primary)',
      },
    },
    overlay: {
      // Floating panels — select dropdowns, popovers — are solid surfaces one
      // step up from the page (`--color-surface-overlay`), a 1px border and a
      // tight shadow (from `.p-select-overlay` / `.p-popover` in styles.css).
      // No translucency / backdrop-blur: that caused open-flicker.
      select: {
        borderRadius: 'var(--radius-md)',
        background: 'var(--color-surface-overlay)',
        borderColor: 'var(--color-border-default)',
        color: 'var(--color-text-primary)',
      },
      popover: {
        borderRadius: 'var(--radius-md)',
        padding: 'var(--spacing-sm)',
        background: 'var(--color-surface-overlay)',
        borderColor: 'var(--color-border-default)',
        color: 'var(--color-text-primary)',
      },
      modal: {
        borderRadius: 'var(--radius-dialog)',
        padding: 'var(--spacing-lg)',
        background: 'var(--color-surface-raised)',
        borderColor: 'var(--color-border-default)',
        color: 'var(--color-text-primary)',
      },
    },
    mask: {
      // Scrim behind dialogs and drawers, no blur; lighter in light mode (tokens.css).
      background: 'var(--overlay-mask)',
      color: 'var(--color-surface-overlay)',
    },
    surface: {
      0: 'var(--color-surface-base)',
    },
    text: {
      color: 'var(--color-text-primary)',
      hoverColor: 'var(--color-text-primary)',
      mutedColor: 'var(--color-text-secondary)',
      hoverMutedColor: 'var(--color-text-primary)',
    },
    highlight: {
      background: 'color-mix(in srgb, var(--color-action-primary), transparent 88%)',
      focusBackground: 'color-mix(in srgb, var(--color-action-primary), transparent 76%)',
      // The selected-item label stays a neutral high-contrast colour, not the
      // primary hue (Phase 29, Stage 10): primary text on the primary@12% tint
      // measured 4.24:1 over the dark overlay surface — below WCAG AA. The tint
      // background + hover state carry the "selected" affordance instead, and
      // --color-text-primary on the tint clears 9:1 on every dark surface.
      color: 'var(--color-text-primary)',
      focusColor: 'var(--color-text-primary)',
    },
  },
  components: {
    // Toggle / select buttons (the Notifications "All | Unread" switch).
    // Aura's checked text is `light-dark({surface.900}, {surface.0})`, and
    // `{surface.0}` is remapped to --color-surface-base above, so the checked
    // label was near-black on a near-black pill in dark mode. A segmented
    // control in our own tokens: a raised track, the checked segment in the
    // primary action colour like the active nav item.
    togglebutton: {
      root: {
        background: 'var(--color-surface-raised)',
        checkedBackground: 'var(--color-surface-raised)',
        hoverBackground: 'var(--color-surface-raised)',
        borderColor: 'var(--color-border-default)',
        checkedBorderColor: 'var(--color-border-default)',
        color: 'var(--color-text-secondary)',
        hoverColor: 'var(--color-text-primary)',
        checkedColor: 'var(--color-action-primary-text)',
      },
      icon: {
        color: 'var(--color-text-secondary)',
        hoverColor: 'var(--color-text-primary)',
        checkedColor: 'var(--color-action-primary-text)',
      },
      content: {
        checkedBackground: 'var(--color-action-primary)',
        checkedShadow: 'none',
      },
    },
    drawer: {
      // Aura's default gives the header uniform overlay.modal.padding (our
      // --spacing-lg) on all four sides. That creates a large dead gap between
      // the drawer title bar and the first line of content in the form.
      // Reducing just the bottom padding closes that gap while keeping the
      // left/right/top chrome consistent with other modal overlays.
      header: {
        padding: 'var(--spacing-lg) var(--spacing-lg) var(--spacing-sm) var(--spacing-lg)',
      },
    },
    // Deliberately decoupled from `semantic.primary` (Phase 29, Stage 0): the
    // dark theme's --color-action-primary (#4f8df7) reads well as *text* on the
    // dark surfaces (5.0-5.9:1) but white label text on it is only 3.2:1 — below
    // WCAG AA. These --component-button-primary-* tokens are a step darker
    // (#2864cc) specifically for that pairing (white text 5.55:1) — see
    // tokens.css's dark-theme block comment for the full contrast audit. Every
    // other primary-coloured surface (links, icons, focus rings, nav highlight)
    // still reads --color-action-primary via `semantic.primary` above.
    button: {
      root: {
        primary: {
          background: 'var(--component-button-primary-background)',
          hoverBackground: 'var(--component-button-primary-background-hover)',
          activeBackground: 'var(--component-button-primary-background-hover)',
          borderColor: 'var(--component-button-primary-background)',
          hoverBorderColor: 'var(--component-button-primary-background-hover)',
          activeBorderColor: 'var(--component-button-primary-background-hover)',
          color: 'var(--component-button-primary-text)',
          hoverColor: 'var(--component-button-primary-text)',
          activeColor: 'var(--component-button-primary-text)',
        },
        // Secondary = a neutral bordered button. Aura's default points this at
        // its own zinc ramp (`{surface.100}` / `{surface.800}`), which isn't
        // remapped to the app tokens — hence the stray near-black slab. This
        // wires it to the surface + border + text tokens.
        secondary: {
          background: 'var(--field-bg)',
          hoverBackground: 'color-mix(in srgb, var(--color-text-primary) 8%, var(--field-bg))',
          activeBackground: 'color-mix(in srgb, var(--color-text-primary) 12%, var(--field-bg))',
          borderColor: 'var(--color-border-strong)',
          hoverBorderColor: 'var(--color-border-strong)',
          activeBorderColor: 'var(--color-border-strong)',
          color: 'var(--color-text-primary)',
          hoverColor: 'var(--color-text-primary)',
          activeColor: 'var(--color-text-primary)',
        },
        danger: {
          background: 'var(--color-action-danger)',
          hoverBackground: 'var(--color-action-danger-hover)',
          activeBackground: 'var(--color-action-danger-active)',
          borderColor: 'var(--color-action-danger)',
          hoverBorderColor: 'var(--color-action-danger-hover)',
          activeBorderColor: 'var(--color-action-danger-active)',
          color: 'var(--color-action-danger-text)',
          hoverColor: 'var(--color-action-danger-text)',
          activeColor: 'var(--color-action-danger-text)',
          focusRing: {
            color: 'var(--color-status-danger)',
            shadow: 'none',
          },
        },
      },
    },
    // Aura's own detailColor formula (`light-dark({surface.700},
    // {surface.0})`) resolves `{surface.0}` through this preset's own
    // `semantic.surface[0]` remap (used for the form-field inset-well look,
    // above) to --color-surface-base — near-black in dark mode — while the
    // toast's own background (styles.css's .p-toast-message override) is a
    // different, only slightly lighter token (--color-surface-overlay).
    // Near-black text on a dark-navy background is unreadable; every
    // severity's formula shares the same `{surface.0}` reference, so every
    // one needs the same override, not just the reported "success" case.
    toast: {
      normal: { detailColor: 'var(--color-text-primary)' },
      info: { detailColor: 'var(--color-text-primary)' },
      success: { detailColor: 'var(--color-text-primary)' },
      warn: { detailColor: 'var(--color-text-primary)' },
      error: { detailColor: 'var(--color-text-primary)' },
      secondary: { detailColor: 'var(--color-text-primary)' },
      contrast: { detailColor: 'var(--color-text-primary)' },
    },
    // Status chips read our own per-theme chip tokens. Aura's defaults are
    // `light-dark()` pairs, which follow the nearest `color-scheme` — AG Grid
    // sets `color-scheme: light` on its wrapper, so every chip in a grid kept
    // its light colours in dark mode (3.65:1, QA DA-22); `info`/`warn` also
    // came from Aura's own sky/orange ramps, not our status tokens.
    tag: {
      primary: {
        background: 'var(--component-chip-info-background)',
        color: 'var(--component-chip-info-text)',
      },
      secondary: {
        background: 'var(--component-chip-neutral-background)',
        color: 'var(--component-chip-neutral-text)',
      },
      success: {
        background: 'var(--component-chip-success-background)',
        color: 'var(--component-chip-success-text)',
      },
      info: {
        background: 'var(--component-chip-info-background)',
        color: 'var(--component-chip-info-text)',
      },
      warn: {
        background: 'var(--component-chip-warning-background)',
        color: 'var(--component-chip-warning-text)',
      },
      danger: {
        background: 'var(--component-chip-danger-background)',
        color: 'var(--component-chip-danger-text)',
      },
    },
    select: {
      option: {
        focusBackground: 'color-mix(in srgb, var(--color-text-primary), transparent 90%)',
        selectedFocusBackground: 'color-mix(in srgb, var(--color-action-primary), transparent 76%)',
        color: 'var(--color-text-primary)',
        focusColor: 'var(--color-text-primary)',
      },
    },
  },
});
