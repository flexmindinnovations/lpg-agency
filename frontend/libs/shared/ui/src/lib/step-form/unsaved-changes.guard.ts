import { inject } from '@angular/core';
import type { CanDeactivateFn } from '@angular/router';
import { ConfirmationService } from 'primeng/api';

/** A page that knows whether leaving it would lose what the user typed. */
export interface HasUnsavedChanges {
  hasUnsavedChanges(): boolean;
}

/**
 * Asks before a stepper form page is left with typed-in changes. A page marks
 * its form pristine once it has saved, so leaving after Save does not ask.
 * Nothing is stored for later: Leave discards what was typed.
 */
export const unsavedChangesGuard: CanDeactivateFn<HasUnsavedChanges> = (page) => {
  if (!page.hasUnsavedChanges()) return true;
  const confirmation = inject(ConfirmationService);
  return new Promise<boolean>((resolve) => {
    confirmation.confirm({
      header: 'Leave without saving?',
      message: 'What you have typed on this page has not been saved and will be lost.',
      acceptLabel: 'Leave',
      rejectLabel: 'Stay',
      acceptButtonStyleClass: 'p-button-danger',
      accept: () => resolve(true),
      reject: () => resolve(false),
    });
  });
};
