# Design Preview

The development-only `/design-preview` and `/design-preview/course` routes use fictional local data to review layouts without changing production records. The preview routes are disabled in production. The selected Index layout is used for the real workspace.

Previewing the authenticated workspace instead can connect to real data. Use disposable test records and explicitly allowlisted authentication redirect URLs. Check mobile and desktop layout, themes, keyboard controls and ownership before release.
