# Project-specific instructions

- The application must run without reading files from `old_project`.
- Code and data may be referenced or copied into this project when permitted by
  their licenses. Keep runtime dependencies within this project or its declared
  packages; the packaged IEC reference spectrum is an approved local input.
- Do not display archived figures from `old_project`. Generate figures from the
  active study and its calculated results.
- Do not distribute the old-project comparison examples or study-specific
  regression fixtures. Use independently designed examples and tests instead.
- Preserve existing user databases, studies, assets, and result artifacts unless
  the user explicitly approves a specific change.
- Workspace `.sgap` bundles are strict `schemaVersion: 2`. Do not restore
  fallback or migration support for version 1/older bundles unless the user
  explicitly changes this rule. Version 2 requires complete per-PV and
  per-receptor parameters.
