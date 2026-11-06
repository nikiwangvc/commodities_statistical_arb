"""Explicit report-text rules, separate from the preserved gold baseline.

Only entry is directly operationalized here. The PDF does not specify a full
return-sigma stop formula; see report_rules_protocol.md before enabling one.
"""
import math


def reverting_entry_direction(previous_z, current_z, entry_z=2.0):
    """Enter outside the threshold only while moving toward zero on the same side.

    Returns +1 for long spread, -1 for short spread, or 0 for no entry.
    The previous z must use the same frozen model as the current z. A model
    update must reset/recompute previous z; values from different fits cannot
    establish reversion. One observation is an explicit interpretation of
    the PDF's otherwise unspecified 'signs of mean reversion'.
    """
    if not all(math.isfinite(x) for x in (previous_z,current_z,entry_z)):
        return 0
    if entry_z <= 0:
        raise ValueError('entry_z must be positive')
    if abs(current_z) <= entry_z:
        return 0
    if previous_z*current_z <= 0 or abs(current_z) >= abs(previous_z):
        return 0
    return -1 if current_z > 0 else 1
