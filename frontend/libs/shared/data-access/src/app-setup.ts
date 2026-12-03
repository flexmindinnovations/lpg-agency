// Secondary entry point for the dashboard's start-up code only
// (`app.config.ts` and `app.routes.ts`): interceptors, the error handler,
// the toast service, the API configuration, `AuthService` and the route guards.
//
// Start-up code is in the initial bundle, and anything it imports from the
// main `@lpg/shared/data-access` barrel puts the whole barrel's dependency
// graph there too: every generated API function a lazy page uses (about 300
// files, 97 kB) ended up in `main.js`. Importing from this narrower entry
// point keeps those functions in the lazy chunks of the pages that call them.
// Same reasoning as `@lpg/shared/ui/app-shell`. Everything else imports from
// `@lpg/shared/data-access`.
export * from './lib/app-error-handler';
export * from './lib/auth.guard';
export * from './lib/auth.interceptor';
export * from './lib/auth.service';
export * from './lib/correlation.interceptor';
export * from './lib/generated/api-configuration';
export * from './lib/global-error-toast.interceptor';
export * from './lib/hard-navigate';
export * from './lib/license.guard';
export * from './lib/module.guard';
export * from './lib/permission.guard';
export * from './lib/platform-auth.guard';
export * from './lib/problem-details';
export * from './lib/services/app-message.service';
