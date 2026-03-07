from datetime import datetime, date, time, timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from booking.models import Master, Service, Appointment


class Command(BaseCommand):
    help = "Создаёт демо-данные"

    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true")

    def handle(self, *args, **options):
        if options["clear"]:
            Appointment.objects.all().delete()
            self.stdout.write("Appointments cleared")

        m1, _ = Master.objects.get_or_create(full_name="Иван Иванов", defaults={"phone": "+996700111222", "is_active": True})
        m2, _ = Master.objects.get_or_create(full_name="Алина Садыкова", defaults={"phone": "+996700333444", "is_active": True})
        m1.is_active = True; m1.save()
        m2.is_active = True; m2.save()

        s1, _ = Service.objects.get_or_create(name="Стрижка", defaults={"duration_minutes": 60, "price": 500, "is_active": True})
        s2, _ = Service.objects.get_or_create(name="Борода", defaults={"duration_minutes": 60, "price": 300, "is_active": True})
        s1.is_active = True; s1.duration_minutes = 60; s1.price = 500; s1.save()
        s2.is_active = True; s2.duration_minutes = 60; s2.price = 300; s2.save()

        tz = timezone.get_current_timezone()
        day = date.today() + timedelta(days=1)

        def mk(client, phone, master, service, hm, status):
            start = timezone.make_aware(datetime.combine(day, time(hm[0], hm[1])), tz)
            end = start + timedelta(minutes=service.duration_minutes)
            Appointment.objects.create(
                client_name=client,
                client_phone=phone,
                master=master,
                service=service,
                start_at=start,
                end_at=end,
                status=status,
            )

        mk("Влад", "+996707254377", m1, s1, (12, 30), Appointment.Status.NEW)
        mk("Сергей", "+996707111000", m1, s2, (14, 30), Appointment.Status.CONFIRMED)
        mk("Валерий", "+996705000111", m2, s1, (15, 30), Appointment.Status.CANCELED)
        mk("Влад2", "+996707254377", m1, s1, (16, 30), Appointment.Status.DONE)

        self.stdout.write(self.style.SUCCESS("✅ seed_demo done"))