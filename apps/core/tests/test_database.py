import pytest
from django.db import connection


@pytest.mark.django_db
def test_database_is_mysql_family():
    assert connection.vendor == "mysql"
    with connection.cursor() as c:
        c.execute("SELECT @@character_set_database")
        assert c.fetchone()[0] == "utf8mb4"
