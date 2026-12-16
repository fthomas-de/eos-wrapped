from django.db import migrations, models


def activate_2026(apps, schema_editor):
    # the only year with reviews so far: without it the update would close the app
    apps.get_model("eos_wrapped", "ActiveYear").objects.create(year=2026)


class Migration(migrations.Migration):

    dependencies = [
        ("eos_wrapped", "0004_stat_killmail"),
    ]

    operations = [
        migrations.CreateModel(
            name="ActiveYear",
            fields=[
                ("year", models.PositiveSmallIntegerField(primary_key=True, serialize=False)),
            ],
            options={
                "default_permissions": (),
            },
        ),
        migrations.RunPython(activate_2026, migrations.RunPython.noop),
    ]
