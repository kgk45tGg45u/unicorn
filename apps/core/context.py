from django.conf import settings


def site(request):
    """What every page's footer shows: where the source code is (HF-19) and which version is running.
    And whether this is the staging site, where operators have their own page (docs/11, 2026-12-20)."""
    return {
        "SOURCE_URL": settings.SOURCE_URL,
        "UNICORN_VERSION": settings.UNICORN_VERSION,
        "ON_STAGING": settings.STAGING,
    }
