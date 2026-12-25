"""One line in simple words above each part of the membership contract (P15.T32).

The full text below it is what counts. The lines belong to one version of the contract: a new version needs its own
(a test says so), and until then none are shown.
"""

from django.utils.translation import gettext_lazy as _

MEMBERSHIP = {
    1: (
        _("Unicorn is an association that only does what its members have voted for. It owns nothing."),
        _("Some members keep the shared euros in their own bank accounts. The euros belong to all of us."),
        _("We may prepare the tax papers that are needed for the shared euros and for sales to people outside."),
        _("We keep only what we need, locked away. You can see it, change it and have it deleted."),
        _("There is a limit for how many shared euros one member keeps. It changes nothing else: not your work, "
          "not your votes, not a price."),
    ),
}  # fmt: skip


def simple_lines(template) -> tuple:
    return MEMBERSHIP.get(template.version, ()) if template.kind == "membership" else ()
