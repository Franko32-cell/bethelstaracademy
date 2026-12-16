from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("fees", "0007_fee_discount"),
    ]

    operations = [
        migrations.AddField(
            model_name="fee",
            name="pta_fee",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10),
        ),
        migrations.AddField(
            model_name="fee",
            name="first_aid_fee",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10),
        ),
        migrations.AddField(
            model_name="fee",
            name="exams_fee",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10),
        ),
        migrations.AddField(
            model_name="fee",
            name="maintenance_fee",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10),
        ),
        migrations.AddField(
            model_name="fee",
            name="toiletries_fee",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10),
        ),
        migrations.AddField(
            model_name="fee",
            name="report_fee",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10),
        ),
        migrations.AddField(
            model_name="fee",
            name="graduation_fee",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10),
        ),
        migrations.AddField(
            model_name="fee",
            name="disp_fee",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10),
        ),
    ]
