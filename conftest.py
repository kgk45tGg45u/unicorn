import pytest
from cryptography.fernet import Fernet


@pytest.fixture(autouse=True, scope="session")
def berlin_time_table_built_first():
    """The table of Berlin time changes is built once and kept. A test that freezes the clock must not be the one
    that builds it: the table would come out wrong for the rest of the run."""
    from apps.core.dbbackend import base

    base.utc_offsets("Europe/Berlin")


@pytest.fixture(autouse=True)
def plain_http_in_tests(settings):
    """The test client speaks plain HTTP; the redirect to HTTPS is tested on its own (P14.T06)."""
    settings.SECURE_SSL_REDIRECT = False


@pytest.fixture
def settings_en(settings):
    settings.LANGUAGE_CODE = "en"
    return settings


@pytest.fixture(autouse=True)
def test_keys_and_private_media(settings, tmp_path):
    """Tests never use the real keys or the real private folder."""
    settings.UNICORN_MASTER_KEY = Fernet.generate_key().decode()
    settings.UNICORN_HMAC_KEY = "ab" * 32
    settings.PRIVATE_MEDIA_ROOT = str(tmp_path / "private_media")
