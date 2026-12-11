"""
Staff web dashboard: overview, orders, simple reports.
Login: Django admin user (is_staff) at /admin/login/?next=/staff/
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count, Sum, Q
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Order


def _maps_links(order):
    lat = order.delivery_latitude
    lng = order.delivery_longitude
    a = order.shipping_address
    if lat is not None and lng is not None:
        coords = f"{lat},{lng}"
        return {
            "coords": coords,
            "gmaps": f"https://www.google.com/maps/dir/?api=1&destination={coords}",
            "waze": f"https://waze.com/ul?ll={coords}&navigate=yes",
            "label": coords,
        }
    if a:
        q = f"{a.street}, {a.city}, {a.region}"
        from urllib.parse import quote

        qe = quote(q)
        return {
            "coords": q,
            "gmaps": f"https://www.google.com/maps/dir/?api=1&destination={qe}",
            "waze": f"https://waze.com/ul?q={qe}&navigate=yes",
            "label": q,
        }
    return None


@staff_member_required
def dashboard(request):
    now = timezone.now()
    today = now.date()
    month_start = today.replace(day=1)

    qs = Order.objects.all()
    paid_statuses = [
        "paid",
        "confirmed",
        "preparing",
        "ready_for_delivery",
        "out_for_delivery",
        "delivered",
    ]

    today_orders = qs.filter(created_at__date=today)
    month_orders = qs.filter(created_at__date__gte=month_start)

    def revenue(q):
        r = q.filter(status__in=paid_statuses).aggregate(s=Sum("total"))["s"]
        return r or Decimal("0.00")

    status_counts = {
        row["status"]: row["c"]
        for row in qs.values("status").annotate(c=Count("id"))
    }

    attention = (
        qs.filter(
            status__in=[
                "paid",
                "confirmed",
                "preparing",
                "ready_for_delivery",
                "out_for_delivery",
            ]
        )
        .select_related("customer", "shipping_address")
        .order_by("-created_at")[:15]
    )

    context = {
        "today_count": today_orders.count(),
        "today_revenue": revenue(today_orders),
        "month_count": month_orders.count(),
        "month_revenue": revenue(month_orders),
        "total_orders": qs.count(),
        "status_counts": status_counts,
        "attention": attention,
        "nav": "dashboard",
    }
    return render(request, "staff/dashboard.html", context)


@staff_member_required
def order_list(request):
    status = request.GET.get("status", "").strip()
    q = request.GET.get("q", "").strip()
    qs = Order.objects.select_related("customer", "shipping_address").order_by(
        "-created_at"
    )
    if status:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(
            Q(order_number__icontains=q)
            | Q(customer__email__icontains=q)
            | Q(customer__phone__icontains=q)
            | Q(customer__first_name__icontains=q)
            | Q(customer__last_name__icontains=q)
        )

    context = {
        "orders": qs[:200],
        "status": status,
        "q": q,
        "status_choices": Order.STATUS_CHOICES,
        "nav": "orders",
    }
    return render(request, "staff/orders.html", context)


@staff_member_required
def order_detail(request, order_id):
    order = get_object_or_404(
        Order.objects.select_related("customer", "shipping_address").prefetch_related(
            "items"
        ),
        pk=order_id,
    )
    context = {
        "order": order,
        "maps": _maps_links(order),
        "status_choices": [c[0] for c in Order.STATUS_CHOICES],
        "nav": "orders",
    }
    return render(request, "staff/order_detail.html", context)


@staff_member_required
@require_POST
def order_set_status(request, order_id):
    order = get_object_or_404(Order, pk=order_id)
    new_status = request.POST.get("status", "").strip()
    allowed = {c[0] for c in Order.STATUS_CHOICES}
    if new_status in allowed:
        try:
            order.status = new_status
            order.save(update_fields=["status", "updated_at"])
        except Exception as e:
            # Terminal lock etc.
            return render(
                request,
                "staff/order_detail.html",
                {
                    "order": order,
                    "maps": _maps_links(order),
                    "status_choices": [c[0] for c in Order.STATUS_CHOICES],
                    "nav": "orders",
                    "error": str(e),
                },
            )
    return redirect("staff-order-detail", order_id=order.id)


@staff_member_required
def reports(request):
    now = timezone.now()
    days = int(request.GET.get("days", "30") or 30)
    days = max(7, min(days, 90))
    since = now - timedelta(days=days)

    qs = Order.objects.filter(created_at__gte=since)
    paid_statuses = [
        "paid",
        "confirmed",
        "preparing",
        "ready_for_delivery",
        "out_for_delivery",
        "delivered",
    ]

    by_status = list(qs.values("status").annotate(c=Count("id")).order_by("-c"))
    by_day = list(
        qs.annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(
            orders=Count("id"),
            revenue=Sum("total", filter=Q(status__in=paid_statuses)),
        )
        .order_by("-day")
    )
    by_fulfillment = list(
        qs.values("delivery_provider").annotate(c=Count("id")).order_by("-c")
    )
    total_revenue = (
        qs.filter(status__in=paid_statuses).aggregate(s=Sum("total"))["s"]
        or Decimal("0.00")
    )

    context = {
        "days": days,
        "by_status": by_status,
        "by_day": by_day,
        "by_fulfillment": by_fulfillment,
        "total_orders": qs.count(),
        "total_revenue": total_revenue,
        "nav": "reports",
    }
    return render(request, "staff/reports.html", context)
