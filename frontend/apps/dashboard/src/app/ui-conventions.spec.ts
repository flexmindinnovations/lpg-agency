import { readdirSync, readFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';

/**
 * The checkable half of "Dashboard UI conventions" in AGENTS.md. It reads the
 * source of every screen, so a new one that goes its own way fails here. When
 * a convention is added there, add its check here.
 */
const WORKSPACE = join(__dirname, '..', '..', '..', '..');

interface Source {
  readonly file: string;
  readonly text: string;
}

function sources(folder: string, kinds = /\.(ts|html)$/): Source[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) {
      return ['node_modules', 'dist', 'generated'].includes(entry.name) ? [] : sources(path, kinds);
    }
    if (!kinds.test(entry.name) || /\.(spec|stories)\.ts$/.test(entry.name)) return [];
    return [
      {
        file: relative(WORKSPACE, path).split(sep).join('/'),
        text: readFileSync(path, 'utf8'),
      },
    ];
  });
}

const ROOTS = [join(WORKSPACE, 'apps', 'dashboard', 'src'), join(WORKSPACE, 'libs')];

const SOURCES = ROOTS.flatMap((root) => sources(root));

/** Stylesheets and component sources (components keep their styles inline). */
const STYLE_SOURCES = ROOTS.flatMap((root) => sources(root, /\.(ts|css|scss)$/));

/** The opening tag of every `<name>` element; attribute values may hold `>`. */
function openingTags(text: string, name: string): string[] {
  const pattern = new RegExp(`<${name}(?=[\\s/>])(?:[^>"']|"[^"]*"|'[^']*')*>`, 'g');
  return text.match(pattern) ?? [];
}

/** `file: what is wrong`, so a failure says where to look. */
function offenders(find: (source: Source) => string[]): string[] {
  return SOURCES.flatMap((source) => find(source).map((what) => `${source.file}: ${what}`));
}

const matches = (pattern: RegExp) => (source: Source) => source.text.match(pattern) ?? [];

/** Grid column objects written out in a file (nested up to two deep). */
const columnObjects = (source: Source) =>
  source.text.match(/\{\s*field: '[^']+',(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}/g) ?? [];

/** The `{ icon, text, …, onAction }` objects given to `rowActionsColumn`. */
const rowActionObjects = (source: Source) =>
  (
    source.text.match(/\{(?:\s|\/\/[^\n]*\n)*icon: (?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}/g) ?? []
  ).filter((object) => object.includes('onAction:'));

/** What sits between each `<p-drawer …>` and its `</p-drawer>`. */
function drawerBodies(text: string): string[] {
  const tags = /<p-drawer(?=[\s/>])(?:[^>"']|"[^"]*"|'[^']*')*>/g;
  return [...text.matchAll(tags)]
    .filter((tag) => !tag[0].endsWith('/>'))
    .map((tag) => {
      const start = tag.index + tag[0].length;
      return text.slice(start, text.indexOf('</p-drawer>', start));
    });
}

/** `body` without its top-level `<ng-template>` blocks whose opening tag matches `which`. */
function withoutTemplates(body: string, which: RegExp): string {
  let rest = body;
  for (let open = rest.search(which); open >= 0; open = rest.search(which)) {
    const tags = /<ng-template\b|<\/ng-template>/g;
    tags.lastIndex = open;
    let depth = 0;
    let end = rest.length;
    for (let tag = tags.exec(rest); tag; tag = tags.exec(rest)) {
      depth += tag[0] === '</ng-template>' ? -1 : 1;
      if (depth === 0) {
        end = tag.index + tag[0].length;
        break;
      }
    }
    rest = rest.slice(0, open) + rest.slice(end);
  }
  return rest;
}

const oneLine = (code: string) => code.replace(/\s+/g, ' ').slice(0, 90);

const outsideSharedUi = (found: string) => !found.startsWith('libs/shared/ui/');

describe('Dashboard UI conventions (AGENTS.md)', () => {
  it('reads the screens it is meant to check', () => {
    const selects = SOURCES.flatMap((source) => openingTags(source.text, 'p-select'));

    expect(SOURCES.length).toBeGreaterThan(100);
    expect(selects.length).toBeGreaterThan(100);
  });

  it('gives every dropdown a search box that clears when it closes', () => {
    const unsearchable = offenders((source) =>
      openingTags(source.text, 'p-select')
        .filter(
          (tag) => !/\s\[filter\]="true"/.test(tag) || !/\s\[resetFilterOnHide\]="true"/.test(tag),
        )
        .map(oneLine),
    );

    expect(unsearchable).toEqual([]);
  });

  it('uses one kind of dropdown', () => {
    expect(offenders(matches(/<(p-autocomplete|p-dropdown|select)(?=[\s/>])/g))).toEqual([]);
  });

  it('uses the shared status chip, not a page of its own', () => {
    const own = offenders(matches(/class \w+Status\w*Cell\b/g)).filter(outsideSharedUi);

    expect(own).toEqual([]);
  });

  it('builds the Actions column with rowActionsColumn', () => {
    // A data column may be headed "Action" (what was done) if it is a chip.
    const handBuilt = offenders((source) =>
      columnObjects(source)
        .filter((column) => /header: 'Actions?'/.test(column) && !column.includes('ActionChipCell'))
        .map(oneLine),
    ).filter(outsideSharedUi);

    expect(handBuilt).toEqual([]);
  });

  it('makes a row button red when it deletes, removes or switches off', () => {
    const plain = offenders((source) =>
      rowActionObjects(source)
        .filter((action) => /text: [^\n]*'(Delete|Remove|Deactivate)\b/.test(action))
        .filter((action) => !/severity:[^\n]*'danger'/.test(action))
        .map(oneLine),
    );

    expect(SOURCES.flatMap(rowActionObjects).length).toBeGreaterThan(5);
    expect(plain).toEqual([]);
  });

  it('heads each section with a section card, not a bare heading', () => {
    const bare = offenders(
      matches(/<h[2-6][^>]*class="(?:section-title|section-heading|detail-heading)"[^>]*>/g),
    );

    expect(bare).toEqual([]);
  });

  it("draws a table's border once, so a card can turn its sides off", () => {
    // AG Grid frames the table again inside our own border, and that inner
    // frame ignores the section card.
    const grid = SOURCES.find((source) => source.file.endsWith('/data-grid.component.ts'));

    expect(grid?.text).toContain('--ag-wrapper-border: none;');
  });

  it('gives filter-bar buttons the height of the fields beside them', () => {
    // ADR-064 (amended): a button in a filter bar is as tall as the selects and
    // inputs in the same row. Page actions in the breadcrumb row and buttons in
    // drawers and dialogs stay compact (--component-action-height).
    const styles = STYLE_SOURCES.find((source) => source.file === 'apps/dashboard/src/styles.css');

    expect(styles?.text).toMatch(
      /\.data-toolbar \.p-button:not\(\.p-button-link\) \{\s*min-block-size: var\(--component-control-height\);/,
    );
  });

  it('uses only spacing tokens that exist', () => {
    // A made-up token (`--space-4`) is silently ignored by the browser, so the
    // gap it was meant to give just vanishes. The real ones are `--spacing-*`.
    const real = new Set(['none', 'xs', 'sm', 'md', 'lg', 'xl', '2xl']);
    const wrong = STYLE_SOURCES.flatMap((source) =>
      [...source.text.matchAll(/var\(--(spacing|space)-([a-z0-9]+)/g)]
        .filter(([, family, size]) => family === 'space' || !real.has(size))
        .map(([token]) => `${source.file}: ${token})`),
    );

    expect(wrong).toEqual([]);
  });

  it('keeps every surface solid, with no blur', () => {
    // ADR-082: the page is one plain colour and every surface on it is solid.
    // A live blur also costs paint time on every frame (#225).
    const blurs = STYLE_SOURCES.flatMap((source) =>
      (source.text.match(/^\s*(?:-webkit-)?backdrop-filter:[^;]*;/gm) ?? [])
        .filter((rule) => !/backdrop-filter: none;$/.test(rule.trim()))
        .map((rule) => `${source.file}: ${rule.trim()}`),
    );
    const tokens = readFileSync(
      join(WORKSPACE, 'libs/shared/design-tokens/src/lib/tokens.css'),
      'utf8',
    );
    const seeThrough = (
      tokens.match(/--(?:app-canvas|surface-pane|component-card-background):[^;]*;/g) ?? []
    ).filter((value) => /rgba|transparent|url\(|gradient/.test(value));

    expect(blurs).toEqual([]);
    expect(tokens).toContain('--app-canvas:');
    expect(seeThrough).toEqual([]);
  });

  it('shows a record with the label on the left and its value beside it', () => {
    // A totals strip above a table is a set of figures, not a record.
    const TOTALS_STRIPS = ['cash-handover-register.html', 'daily-sales.html', 'gst-filing.html'];
    const ownLayout = offenders((source) =>
      TOTALS_STRIPS.some((name) => source.file.endsWith(`/${name}`))
        ? []
        : openingTags(source.text, 'dt')
            .filter((tag) => !/class="(detail-label|info-label|detail-field__label)\b/.test(tag))
            .map(oneLine),
    );

    expect(ownLayout).toEqual([]);
  });

  it('gives every side drawer one of the two shared widths', () => {
    // The customer profile is a full record beside its list; the notification
    // panel is sized by its own stylesheet.
    const OWN_SIZE = /max\(45vw|lpg-notification-drawer/;
    const ownWidth = offenders((source) =>
      openingTags(source.text, 'p-drawer')
        .filter((tag) => !tag.includes('var(--drawer-width') && !OWN_SIZE.test(tag))
        .map(oneLine),
    ).filter(outsideSharedUi);

    expect(ownWidth).toEqual([]);
  });

  it('keeps a side drawer for short forms: more than ten fields is a stepper page', () => {
    // Customers, cylinder units and inventory have drawers of nine or ten fields,
    // so ten is the line. A longer form is an `lpg-step-form` page (feature 86).
    const MOST_FIELDS_IN_A_DRAWER = 10;
    expect(
      offenders((source) =>
        drawerBodies(source.text)
          .map((body) => (body.match(/<lpg-form-field(?=[\s/>])/g) ?? []).length)
          .filter((fields) => fields > MOST_FIELDS_IN_A_DRAWER)
          .map((fields) => `a drawer holds ${fields} form fields; use an lpg-step-form page`),
      ),
    ).toEqual([]);
  });

  it('builds a stepper page with lpg-step-form, not a stepper of its own', () => {
    // The customer onboarding wizard predates `lpg-step-form` and is to be moved onto it.
    const ALLOWED = [
      'libs/shared/ui/src/lib/step-form/step-form.component.ts',
      'libs/customer/feature-customers/src/lib/onboarding-wizard/customer-onboarding-wizard.component.html',
    ];
    expect(
      offenders((source) =>
        !ALLOWED.includes(source.file) && /<p-stepper[\s>]/.test(source.text)
          ? ['<p-stepper> used directly; use <lpg-step-form>']
          : [],
      ),
    ).toEqual([]);
  });

  it('builds a side drawer only when it opens', () => {
    // Content written straight inside <p-drawer> is built with the page, even
    // while the drawer is closed: Inventory's nine drawers cost ~3 s of
    // blocked main thread on a slow phone. In <ng-template #content> PrimeNG
    // builds it when the drawer opens. Headers and footers keep their own
    // templates.
    const OWN_TEMPLATE = /<ng-template #(header|footer|closeicon|content|headless)\b/;
    const eager = offenders((source) =>
      drawerBodies(source.text)
        .map((body) => withoutTemplates(body, OWN_TEMPLATE).replace(/<!--[\s\S]*?-->/g, ''))
        .filter((rest) => rest.trim() !== '')
        .map(oneLine),
    ).filter(outsideSharedUi);

    expect(SOURCES.flatMap((source) => drawerBodies(source.text)).length).toBeGreaterThan(40);
    expect(eager).toEqual([]);
  });

  it('does not use link text as a row button', () => {
    // A link opens the record named in its cell; anything else is a button.
    const linkButtons = offenders((source) =>
      columnObjects(source)
        .filter(
          (column) => column.includes('onLinkClick') && /field: '(id|action|actions)'/.test(column),
        )
        .map(oneLine),
    );

    expect(linkButtons).toEqual([]);
  });

  it('shows a state in a grid as a chip', () => {
    // Column objects whose field names a state, without a chip renderer.
    const STATE_FIELD =
      /field: '(status|is_active|is_enabled\w*|kyc_status|payment_status|app_login|role|booking_source)'/;
    const plain = offenders((source) =>
      columnObjects(source)
        .filter((column) => STATE_FIELD.test(column) && !column.includes('cellRenderer:'))
        .map(oneLine),
    );

    expect(plain).toEqual([]);
  });

  it('names every text input for a screen reader', () => {
    // A placeholder is not a name: it goes away when typing and many readers skip it.
    const NAMED =
      /aria-label|ariaLabel|aria-labelledby|ariaLabelledBy|\[attr\.aria|\[id\]|\[attr\.id\]/;
    const unnamed = offenders((source) =>
      openingTags(source.text, 'input')
        .filter((tag) => !/type="(hidden|checkbox|radio|file)"/.test(tag) && !NAMED.test(tag))
        .filter((tag) => {
          // Or it has a visible <label for> / lpg-form-field for= with its id.
          const id = /\sid="([^"]+)"/.exec(tag)?.[1];
          return !id || !new RegExp(`\\bfor="${id}"`).test(source.text);
        })
        .map(oneLine),
    );

    expect(unnamed).toEqual([]);
  });

  it('labels a dropdown through lpg-form-field, not a <label for> aimed at it', () => {
    // A PrimeNG select is a <span role="combobox">: a label cannot name it, so a
    // screen reader reads the placeholder instead. lpg-form-field names it by
    // reference (aria-labelledby).
    const aimedAtDropdown = offenders((source) => {
      const labelled = new Set(
        [...source.text.matchAll(/<label\b[^>]*?\bfor="([^"]+)"/g)].map((match) => match[1]),
      );
      return ['p-select', 'lpg-search-select', 'p-cascadeselect', 'p-treeselect']
        .flatMap((tag) => openingTags(source.text, tag))
        .filter((tag) => labelled.has(/\sinputId="([^"]+)"/.exec(tag)?.[1] ?? '\u0000'))
        .map(oneLine);
    });

    expect(aimedAtDropdown).toEqual([]);
  });

  it("gives each sidebar item a path that is not inside another item's path", () => {
    // The sidebar marks an item active when the address starts with its path,
    // so `/dispatch/routes` lit up Dispatch as well as Routes. Each module has
    // its own path instead.
    const shell = readFileSync(join(__dirname, 'shell', 'shell-layout.ts'), 'utf8');
    const paths = [...shell.matchAll(/^\s+route: '(\/[^']*)',?$/gm)].map((m) => m[1]);
    const inside = paths.flatMap((outer) =>
      paths
        .filter((inner) => inner !== outer && inner.startsWith(`${outer.replace(/\/$/, '')}/`))
        .map((inner) => `${inner} is inside ${outer}`),
    );

    expect(paths.length).toBeGreaterThan(10);
    expect(inside).toEqual([]);
  });

  it('has theme tokens for every PrimeNG component it imports', () => {
    // The preset carries Aura's tokens only for the components in use, and a
    // component without its tokens renders unstyled. Imports that are not
    // components, or whose tokens live under another component, are mapped.
    const TOKENS_OF: Record<string, string | null> = {
      api: null,
      config: null,
      inputicon: 'iconfield',
      inputgroupaddon: 'inputgroup',
      inputpassword: 'password',
    };
    const preset = readFileSync(
      join(WORKSPACE, 'libs/shared/design-tokens/src/lib/primeng-preset.ts'),
      'utf8',
    );
    const withTokens = new Set(
      [...preset.matchAll(/from '@primeuix\/themes\/aura\/([a-z]+)'/g)].map((m) => m[1]),
    );
    const missing = offenders((source) =>
      [...source.text.matchAll(/from 'primeng\/([a-z]+)'/g)]
        .map((m) => (m[1] in TOKENS_OF ? TOKENS_OF[m[1]] : m[1]))
        .filter((name): name is string => name !== null && !withTokens.has(name))
        .map((name) => `no Aura tokens for ${name} in primeng-preset.ts`),
    );

    expect(withTokens.size).toBeGreaterThan(20);
    expect(missing).toEqual([]);
  });
});
