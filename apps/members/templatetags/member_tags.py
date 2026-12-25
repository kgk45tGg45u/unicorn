from django import template

from apps.members import services

register = template.Library()


@register.simple_tag
def trial_year_ends():
    """The day from which new people can join, or nothing when they already can."""
    return services.trial_ends_at() if services.in_trial_year() else None
