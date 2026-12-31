"""Pi Runner MVP.

A small, safe, manually started runner that polls GitHub Issues and invokes the
locally installed Pi Agent only after explicit human approval.

This package uses only the Python standard library. The GitHub token is read
exclusively from the ``GITHUB_TOKEN`` environment variable and is never stored
or logged.
"""

__version__ = "0.1.0"
