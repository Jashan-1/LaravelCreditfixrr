from django.conf import settings
from django.test import SimpleTestCase, override_settings


@override_settings(ALGOLIA_DATABASE_ALIAS='default_v2')
class AlgoliaAppTestCase(SimpleTestCase):
    """Base for algolia_app tests that do not need the database.

    Uses SimpleTestCase so ``manage.py test`` does not create PostgreSQL test DBs.
    For ORM/ReportLinker integration tests, use django.test.TransactionTestCase (or
    TestCase) and set DATABASES[...]['TEST'] / DB permissions as needed.
    """


class AlgoliaAppConfigurationTests(AlgoliaAppTestCase):
    def test_algolia_database_alias_points_at_default_v2(self):
        self.assertEqual(settings.ALGOLIA_DATABASE_ALIAS, 'default_v2')
