# Project-specific instructions

- The application must use only files within this project and dependencies
  declared by its packages at runtime.
- Code and data may be copied into this project when permitted by their licenses;
  the packaged IEC reference spectrum is an approved local input.
- Generate displayed figures from the active study and its calculated results.
- Use independently designed examples and synthetic tests rather than external
  study-specific comparison fixtures.
- Preserve existing user databases, studies, assets, and result artifacts unless
  the user explicitly approves a specific change.
- Workspace `.sgap` bundles are strict `schemaVersion: 2`. Do not restore
  fallback or migration support for version 1/older bundles unless the user
  explicitly changes this rule. Version 2 requires complete per-PV and
  per-receptor parameters.
