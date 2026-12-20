"""The small "test person" mark next to fake people's names (staging only; the owner's choice of 2026-12-20)."""

from django import template
from django.conf import settings
from django.utils.html import format_html
from django.utils.translation import gettext as _

register = template.Library()


def _test_member_ids(context) -> set:
    """The members the test world plays, looked up once per page."""
    from apps.testworld.models import Person

    request = context.get("request")
    ids = getattr(request, "_test_member_ids", None)
    if ids is None:
        ids = set(Person.objects.filter(member__isnull=False).values_list("member_id", flat=True))
        if request is not None:
            request._test_member_ids = ids
    return ids


@register.simple_tag(takes_context=True)
def test_mark(context, member):
    """`{% test_mark member %}` or `{% test_mark unit.created_by_id %}`: the mark if that member is fake."""
    if not settings.STAGING or member is None:
        return ""
    if getattr(member, "pk", member) not in _test_member_ids(context):
        return ""
    return format_html(
        ' <span class="badge text-bg-warning" title="{}">{}</span>',
        _("A fake person of the test world on staging"),
        _("test person"),
    )
