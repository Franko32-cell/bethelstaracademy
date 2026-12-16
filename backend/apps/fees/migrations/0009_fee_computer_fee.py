from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("fees", "0008_add_itemised_fee_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="fee",
            name="computer_fee",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10),
        ),
    ]
