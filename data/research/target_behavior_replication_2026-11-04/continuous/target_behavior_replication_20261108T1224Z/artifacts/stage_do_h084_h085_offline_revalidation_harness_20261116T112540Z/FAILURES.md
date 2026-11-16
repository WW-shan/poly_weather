# Failures and corrections

- Initial harness implementation placed the derived artifact destination inside
  the synthetic source fixture. The build test recursively copied the
  destination into itself and failed with `File name too long`. The builder now
  refuses a destination inside the source and excludes the work directory from
  the source mirror. The failed first test run is preserved as a described
  engineering attempt, not as a passing result.
- No live H-073 fetch was attempted in this cycle. No H-073 outcome was read.
