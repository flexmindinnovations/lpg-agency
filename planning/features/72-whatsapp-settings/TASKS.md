# Tasks

- [x] Migration: `messaging.whatsapp_credential`, RLS, token resolver function
- [x] Application: credential use cases (get / set / remove / rotate), validation, blank-keeps
- [x] Infrastructure: encrypted repository, tenant resolver, Graph API number check, per-agency sender
- [x] API: `/whatsapp-settings` endpoints, per-agency webhook routes
- [x] Job resolves the tenant and access token per agency
- [x] Dashboard: Settings > WhatsApp
- [x] Tests: unit (rules), integration smoke (encryption, audit, handshake, signature, isolation), dashboard spec
- [ ] First real run against Meta with an agency's test number (needs Meta credentials)
