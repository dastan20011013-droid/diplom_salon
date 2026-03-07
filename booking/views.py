import os
from django.http import HttpResponse
from django.contrib.auth import get_user_model
from django.views.decorators.http import require_GET
from datetime import datetime, date, time, timedelta
from django.shortcuts import render
from django.utils import timezone

from .models import Master, Service, Appointment
from django.http import HttpResponse
from django.contrib.auth import get_user_model
from django.views.decorators.http import require_GET


WORK_START = time(10, 0)
WORK_END = time(19, 0)
STEP_MINUTES = 30


def home(request):
    masters = Master.objects.filter(is_active=True).order_by("full_name")
    services = Service.objects.filter(is_active=True).order_by("name")
    return render(request, "booking/home.html", {"masters": masters, "services": services})


def _get_free_slots(master: Master, day: date, duration_min: int):
    tz = timezone.get_current_timezone()

    day_start = timezone.make_aware(datetime.combine(day, WORK_START), tz)
    day_end = timezone.make_aware(datetime.combine(day, WORK_END), tz)

    duration = timedelta(minutes=duration_min)
    step = timedelta(minutes=STEP_MINUTES)

    busy = list(
        Appointment.objects.filter(
            master=master,
            status__in=[Appointment.Status.NEW, Appointment.Status.CONFIRMED],
            start_at__lt=day_end,
            end_at__gt=day_start,
        ).order_by("start_at")
    )

    slots = []
    cur = day_start
    while cur + duration <= day_end:
        cur_end = cur + duration

        conflict = False
        for a in busy:
            if a.start_at < cur_end and a.end_at > cur:
                conflict = True
                break

        if not conflict:
            slots.append(cur)

        cur += step

    return slots


def book(request):
    masters = Master.objects.filter(is_active=True).order_by("full_name")
    services = Service.objects.filter(is_active=True).order_by("name")

    error = None
    slots = []
    form = {
        "client_name": "",
        "client_phone": "",
        "service_id": "",
        "master_id": "",
        "day": date.today().isoformat(),
        "slot": "",
    }

    if request.method == "POST":
        action = request.POST.get("action", "show_slots")

        form["client_name"] = request.POST.get("client_name", "").strip()
        form["client_phone"] = request.POST.get("client_phone", "").strip()
        form["service_id"] = request.POST.get("service_id", "")
        form["master_id"] = request.POST.get("master_id", "")
        form["day"] = request.POST.get("day", "")
        form["slot"] = request.POST.get("slot", "")

        if not form["service_id"] or not form["master_id"] or not form["day"]:
            error = "Выберите услугу, мастера и дату."
        else:
            try:
                service = Service.objects.get(id=form["service_id"], is_active=True)
                master = Master.objects.get(id=form["master_id"], is_active=True)
                day = date.fromisoformat(form["day"])

                slots = _get_free_slots(master, day, service.duration_minutes)
                if action == "show_slots":
                    form["slot"] = ""

                if action == "create":
                    if not form["client_name"] or not form["client_phone"]:
                        error = "Введите имя и телефон."
                    elif not form["slot"]:
                        error = "Выберите время из списка."
                    else:
                        tz = timezone.get_current_timezone()
                        start_at = timezone.make_aware(datetime.fromisoformat(form["slot"]), tz)
                        end_at = start_at + timedelta(minutes=service.duration_minutes)

                        conflict = Appointment.objects.filter(
                            master=master,
                            status__in=[Appointment.Status.NEW, Appointment.Status.CONFIRMED],
                            start_at__lt=end_at,
                            end_at__gt=start_at,
                        ).exists()

                        if conflict:
                            error = "Это время уже занято. Выберите другое."
                        else:
                            appt = Appointment.objects.create(
                                client_name=form["client_name"],
                                client_phone=form["client_phone"],
                                master=master,
                                service=service,
                                start_at=start_at,
                                end_at=end_at,
                                status=Appointment.Status.NEW,
                            )
                            return render(request, "booking/success.html", {
                                "appointment_id": appt.id,
                                "master": master,
                                "service": service,
                                "start_at": start_at,
                                "end_at": end_at,
                                "client_name": form["client_name"],
                            })

            except Exception as e:
                print("BOOK ERROR:", repr(e))
                error = f"Ошибка: {e}"

    return render(request, "booking/book.html", {
        "masters": masters,
        "services": services,
        "error": error,
        "form": form,
        "slots": slots,
    })


def my(request):
    error = None
    msg = None
    phone = ""
    appointments = []

    if request.method == "POST":
        action = request.POST.get("action", "show")
        phone = request.POST.get("phone", "").strip()

        if not phone:
            error = "Введите телефон."
        else:
            if action == "cancel":
                appt_id = request.POST.get("id")
                Appointment.objects.filter(
                    id=appt_id,
                    client_phone=phone,
                    status__in=[Appointment.Status.NEW, Appointment.Status.CONFIRMED],
                ).update(status=Appointment.Status.CANCELED)
                msg = "Запись отменена (если она была активной)."

            appointments = list(
                Appointment.objects.filter(client_phone=phone)
                .select_related("master", "service")
                .order_by("-start_at")
            )

            if action == "show" and not appointments:
                msg = "Записей по этому телефону не найдено."

    return render(request, "booking/my.html", {
        "error": error,
        "msg": msg,
        "phone": phone,
        "appointments": appointments,
    })


def report(request):
    """
    Отчёт по мастерам за период (План/Факт/Отмены):
    План: NEW + CONFIRMED
    Факт: DONE
    Отмены: CANCELED
    Для каждого мастера считаем: количество, минуты, выручку.
    """
    error = None
    rows = []
    form = {"date_from": "", "date_to": ""}

    if request.method == "POST":
        form["date_from"] = request.POST.get("date_from", "")
        form["date_to"] = request.POST.get("date_to", "")

        try:
            d_from = date.fromisoformat(form["date_from"])
            d_to = date.fromisoformat(form["date_to"])

            if d_from > d_to:
                error = "Дата 'с' не может быть больше даты 'по'."
            else:
                tz = timezone.get_current_timezone()
                start_dt = timezone.make_aware(datetime.combine(d_from, time(0, 0)), tz)
                end_dt = timezone.make_aware(datetime.combine(d_to, time(23, 59)), tz)

                qs = (
                    Appointment.objects.filter(
                        start_at__gte=start_dt,
                        start_at__lte=end_dt,
                    )
                    .select_related("master", "service")
                )

                by_master = {}

                def get_row(a):
                    mid = a.master_id
                    if mid not in by_master:
                        by_master[mid] = {
                            "master": a.master.full_name,

                            "plan_count": 0,
                            "plan_minutes": 0,
                            "plan_revenue": 0,

                            "fact_count": 0,
                            "fact_minutes": 0,
                            "fact_revenue": 0,

                            "cancel_count": 0,
                            "cancel_minutes": 0,
                            "cancel_revenue": 0,
                        }
                    return by_master[mid]

                for a in qs:
                    minutes = int((a.end_at - a.start_at).total_seconds() // 60)
                    price = int(a.service.price)

                    r = get_row(a)

                    if a.status in [Appointment.Status.NEW, Appointment.Status.CONFIRMED]:
                        r["plan_count"] += 1
                        r["plan_minutes"] += minutes
                        r["plan_revenue"] += price
                    elif a.status == Appointment.Status.DONE:
                        r["fact_count"] += 1
                        r["fact_minutes"] += minutes
                        r["fact_revenue"] += price
                    elif a.status == Appointment.Status.CANCELED:
                        r["cancel_count"] += 1
                        r["cancel_minutes"] += minutes
                        r["cancel_revenue"] += price

                rows = list(by_master.values())
                # сортируем по фактической выручке, затем по плановой
                rows.sort(key=lambda x: (x["fact_revenue"], x["plan_revenue"]), reverse=True)

        except Exception as e:
            print("REPORT ERROR:", repr(e))
            error = "Введите даты корректно (YYYY-MM-DD)."

    # Итоги по всем мастерам (чтобы внизу была строка СУММА)
    totals = {
        "plan_count": sum(r["plan_count"] for r in rows),
        "plan_minutes": sum(r["plan_minutes"] for r in rows),
        "plan_revenue": sum(r["plan_revenue"] for r in rows),

        "fact_count": sum(r["fact_count"] for r in rows),
        "fact_minutes": sum(r["fact_minutes"] for r in rows),
        "fact_revenue": sum(r["fact_revenue"] for r in rows),

        "cancel_count": sum(r["cancel_count"] for r in rows),
        "cancel_minutes": sum(r["cancel_minutes"] for r in rows),
        "cancel_revenue": sum(r["cancel_revenue"] for r in rows),
    }

    return render(request, "booking/report.html", {
        "error": error,
        "form": form,
        "rows": rows,
        "totals": totals,
        "today": date.today().isoformat(),
    })
@require_GET
def demo_setup(request):
    key = request.GET.get("key", "")
    if key != os.environ.get("DEMO_KEY", ""):
        return HttpResponse("Forbidden", status=403)

    User = get_user_model()
    username = "admin"
    password = "Admin12345"

    if not User.objects.filter(username=username).exists():
        User.objects.create_superuser(username=username, password=password)

    from django.core.management import call_command
    call_command("seed_demo", clear=True)

    return HttpResponse("OK: admin/Admin12345 created + seed_demo done")    