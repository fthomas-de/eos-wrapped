from django.db import migrations, models


def mark_current(apps, schema_editor):
    """Spare the months that already hold everything a rebuild the new column would otherwise ask for.

    The losses per ship type were the last thing added to a snapshot. Before
    2026 there are no kills, so nothing is missing there.
    """
    stats = apps.get_model("eos_wrapped", "Stat").objects.filter(metric="pvp_lost_ships")
    months = apps.get_model("eos_wrapped", "SnapshotMonth").objects
    months.filter(year__lt=2026).update(format=1)
    for year, month in stats.values_list("year", "month").distinct():
        months.filter(year=year, month=month).update(format=1)


class Migration(migrations.Migration):

    dependencies = [
        ("eos_wrapped", "0007_publicranking"),
    ]

    operations = [
        migrations.AddField(
            model_name="snapshotmonth",
            name="format",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="snapshotmonth",
            name="late_kills",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.RunPython(mark_current, migrations.RunPython.noop),
    ]
