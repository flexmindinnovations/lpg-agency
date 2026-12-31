import type { NavItem } from '@lpg/shared/ui/app-shell';

/** A Settings destination. `permission` mirrors the route's `permissionGuard`
 * so the nav never offers a section the router would refuse. */
export interface SettingsSection extends NavItem {
  readonly permission?: string;
  /** The module this section belongs to; it is offered only while that module is on. */
  readonly module?: string;
}

export interface SettingsGroup {
  readonly label: string;
  readonly sections: readonly SettingsSection[];
}

/** Account is personal (every role); Agency is tenant-wide administration. */
export const SETTINGS_GROUPS: readonly SettingsGroup[] = [
  {
    label: 'Account',
    sections: [{ label: 'My Profile', icon: 'pi pi-user', route: '/settings/account' }],
  },
  {
    label: 'Agency',
    sections: [
      {
        label: 'Agency',
        icon: 'pi pi-building',
        route: '/settings/agency',
        permission: 'tenant:read',
      },
      {
        label: 'Configuration',
        icon: 'pi pi-cog',
        route: '/settings/configuration',
        permission: 'tenant:configure',
      },
      {
        label: 'Payments',
        icon: 'pi pi-wallet',
        route: '/settings/payments',
        permission: 'tenant:configure',
      },
      {
        label: 'Invoice Template',
        icon: 'pi pi-file-pdf',
        route: '/settings/invoice-template',
        permission: 'tenant:configure',
      },
      {
        label: 'Online Payments',
        icon: 'pi pi-credit-card',
        route: '/settings/online-payments',
        permission: 'tenant:configure',
      },
      {
        label: 'WhatsApp',
        icon: 'pi pi-whatsapp',
        route: '/settings/whatsapp',
        permission: 'tenant:configure',
      },
      {
        label: 'Notifications',
        icon: 'pi pi-bell',
        route: '/settings/notifications',
        permission: 'tenant:configure',
      },
      {
        label: 'Expense Categories',
        icon: 'pi pi-tags',
        route: '/settings/expense-categories',
        permission: 'tenant:configure',
        module: 'expenses',
      },
      {
        label: 'Feature Flags',
        icon: 'pi pi-flag',
        route: '/settings/feature-flags',
        permission: 'feature_flags:manage_tenant',
      },
      {
        label: 'License',
        icon: 'pi pi-key',
        route: '/settings/license',
        exact: true,
        permission: 'license:manage_tenant',
      },
      {
        label: 'Linked Devices',
        icon: 'pi pi-mobile',
        route: '/settings/license/devices',
        permission: 'license:manage_tenant',
      },
    ],
  },
];

/** The groups (and sections within them) the given permission check allows and
 * whose module, if any, is on; groups left empty are dropped. */
export function visibleSettingsGroups(
  can: (code: string) => boolean,
  moduleOn: (key: string) => boolean = () => true,
): SettingsGroup[] {
  return SETTINGS_GROUPS.map((group) => ({
    label: group.label,
    sections: group.sections.filter(
      (s) => (!s.permission || can(s.permission)) && (!s.module || moduleOn(s.module)),
    ),
  })).filter((group) => group.sections.length > 0);
}
