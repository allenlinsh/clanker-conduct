# Coding workflows

## Choose a design

- Trace one real input from the public entry point to the code responsible for the result. Check whether changing that code meets the request before adding a new component.
- When two designs fit, find a case where they behave differently. For example, click zoom twice before the first animation finishes. Whether the second click counts determines which state the control needs to keep.

## Diagnose a bug

- Reproduce the symptom through the affected entry point. Use the smallest input that still shows it. If an existing test can capture that case, run it and see it fail for the expected reason.
- At the first point where two possible causes predict different results, inspect the value there. For a missing search result, check the retrieved IDs before changing the ranking code.
- Fix the first incorrect result. Repeat the original steps and check a neighboring case that already worked.

## Review a shared change

- Follow the changed value into its readers, including queued jobs, saved records, or other deployed versions when applicable. For a format change, try reading a record written by the previous version.
- For a retried write, consider failure just after the write succeeds and before the caller receives confirmation. Repeat the same request and check the resulting records or external effects.
- For concurrent writes, identify which requests can touch the same record. Test that overlap before adding synchronization. Independent records can usually proceed separately.

## Measure performance

- Pick one user-visible operation and a representative input. Check output, completed work, and errors on both versions. An early exit can look like a speedup.
- Use comparable builds and cache conditions. Alternate baseline and candidate runs on the same machine. Measure cold starts separately if startup matters.
- Report the measurement, unit, number of runs, median, and range. If the difference is within the run-to-run variation, say so. Profile separately to investigate the cause.
