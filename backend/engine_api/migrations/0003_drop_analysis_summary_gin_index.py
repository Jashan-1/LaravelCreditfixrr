# Generated migration to drop problematic GIN index
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('engine_api', '0002_creditprofilesnapshot_analysis_account_history_and_more'),
    ]

    operations = [
        migrations.RunSQL(
            "DROP INDEX IF EXISTS idx_analysis_summary_gin;",
            reverse_sql="-- No reverse migration needed for index drop"
        ),
    ]
