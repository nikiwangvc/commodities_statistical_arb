"""Future live runner package.

Expose `run_future` convenience entrypoint.
"""
from .runner import run_future  # re-export

__all__ = ["run_future"]
