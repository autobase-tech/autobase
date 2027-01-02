"""Match extension fixes with independent backports on maintained branches."""

import re

from ansible.errors import AnsibleFilterError


def extension_fix_action(installed, target, first_fixed):
    """Return repair or verify; never assume an unknown branch inherited a fix."""
    def version(value):
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value):
            raise AnsibleFilterError(f"Review unsupported extension version {value}")
        major, minor, patch = map(int, value.split("."))
        branch = f"{major}.{minor}"
        if branch not in first_fixed:
            raise AnsibleFilterError(f"Review unknown extension branch {branch}")
        return (major, minor, patch), patch >= first_fixed[branch]

    source, fixed = version(installed)
    destination, available = version(target)
    if destination < source or not available:
        raise AnsibleFilterError(f"No safe target for this fix in {installed} -> {target}")
    return "verify" if fixed else "repair"


class FilterModule:
    def filters(self):
        return {"extension_fix_action": extension_fix_action}
