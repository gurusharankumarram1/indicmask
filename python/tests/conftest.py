"""Test-suite configuration.

`_no_skip` makes the run fail when any test is skipped or xfailed, so tests
cannot be silently disabled. `pytester` is used to test that plugin.
"""

pytest_plugins = ["pytester", "_no_skip"]
