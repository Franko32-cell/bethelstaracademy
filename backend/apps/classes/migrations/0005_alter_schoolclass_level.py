from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('classes', '0004_alter_schoolclass_id'),
    ]

    operations = [
        migrations.AlterField(
            model_name='schoolclass',
            name='level',
            field=models.CharField(
                choices=[
                    ('nursery_kg', 'Creche/Nursery'),
                    ('kg', 'Kindergarten'),
                    ('basic_1_6', 'Basic 1-6'),
                    ('basic_7_9', 'Basic 7-9'),
                ],
                default='basic_7_9',
                max_length=20,
            ),
        ),
    ]