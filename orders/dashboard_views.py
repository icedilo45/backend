"""
Staff web portal: dashboard, orders, reports, team (owner), print.
Login: /staff/login/  (Django session — not Firebase)
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth import get_user_model
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from accounts.models import StaffAuditLog
from .models import Order
from .staff_auth import (
    FINAL_STATUSES,
    allowed_next_statuses,
    log_staff_action,
    owner_required,
    portal_login_required,
)

User = get_user_model()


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


@require_http_methods(["GET", "POST"])
def staff_login(request):
    if request.user.is_authenticated and getattr(request.user, "is_portal_user", False):
        return redirect("staff-dashboard")

    error = ""
    if request.method == "POST":
        username = (request.POST.get("username") or "").strip()
        password = request.POST.get("password") or ""
        user = authenticate(request, username=username, password=password)
        if user is None and "@" in username:
            # Allow email login
            try:
                u = User.objects.get(email__iexact=username)
                user = authenticate(request, username=u.username, password=password)
            except User.DoesNotExist:
                user = None
        if user is None:
            error = "Invalid username/email or password."
        elif not getattr(user, "is_portal_user", False):
            error = "This account cannot access the staff portal."
        else:
            login(request, user)
            log_staff_action(request, "login", object_type="user", object_id=user.pk)
            next_url = request.GET.get("next") or "/staff/"
            return redirect(next_url)

    return render(request, "staff/login.html", {"error": error, "nav": "login"})


@require_POST
def staff_logout(request):
    if request.user.is_authenticated:
        log_staff_action(
            request, "logout", object_type="user", object_id=request.user.pk
        )
    logout(request)
    return redirect("staff-login")


@portal_login_required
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
        row["status"]: row["c"] for row in qs.values("status").annotate(c=Count("id"))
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

    return render(
        request,
        "staff/dashboard.html",
        {
            "nav": "dashboard",
            "today_count": today_orders.count(),
            "today_revenue": revenue(today_orders),
            "month_count": month_orders.count(),
            "month_revenue": revenue(month_orders),
            "total_orders": qs.count(),
            "status_counts": status_counts,
            "attention": attention,
            "is_owner": request.user.is_owner,
        },
    )


@portal_login_required
def order_list(request):
    qs = Order.objects.select_related("customer", "shipping_address").order_by(
        "-created_at"
    )
    status = (request.GET.get("status") or "").strip()
    q = (request.GET.get("q") or "").strip()
    if status:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(
            models_q(q)
        )
    return render(
        request,
        "staff/orders.html",
        {
            "nav": "orders",
            "orders": qs[:100],
            "status": status,
            "q": q,
            "status_choices": [c[0] for c in Order.STATUS_CHOICES],
            "is_owner": request.user.is_owner,
        },
    )


def models_q(q):
    from django.db.models import Q

    return (
        Q(order_number__icontains=q)
        | Q(customer__email__icontains=q)
        | Q(customer__phone__icontains=q)
        | Q(customer__first_name__icontains=q)
        | Q(customer__last_name__icontains=q)
    )


@portal_login_required
def order_detail(request, order_id):
    order = get_object_or_404(
        Order.objects.select_related("customer", "shipping_address").prefetch_related(
            "items"
        ),
        pk=order_id,
    )
    next_statuses = allowed_next_statuses(request.user, order.status)
    return render(
        request,
        "staff/order_detail.html",
        {
            "nav": "orders",
            "order": order,
            "maps": _maps_links(order),
            "status_choices": next_statuses,
            "is_final": order.status in FINAL_STATUSES,
            "is_owner": request.user.is_owner,
            "error": request.GET.get("error", ""),
        },
    )


@portal_login_required
@require_POST
def order_set_status(request, order_id):
    order = get_object_or_404(Order, pk=order_id)
    new_status = (request.POST.get("status") or "").strip()
    note = (request.POST.get("note") or "").strip()[:500]

    if order.status in FINAL_STATUSES:
        return redirect(
            f"/staff/orders/{order.id}/?error=This+order+is+final+and+cannot+be+changed."
        )

    allowed = allowed_next_statuses(request.user, order.status)
    if new_status not in allowed:
        return redirect(
            f"/staff/orders/{order.id}/?error=Status+not+allowed+for+your+role."
        )

    old = order.status
    order.status = new_status
    if note:
        extra = f"\n[{timezone.now():%Y-%m-%d %H:%M} {request.user.username}] {note}"
        order.delivery_notes = (order.delivery_notes or "") + extra
    order.save(update_fields=["status", "delivery_notes", "updated_at"])
    log_staff_action(
        request,
        "order_status",
        object_type="order",
        object_id=order.id,
        detail=f"{old} → {new_status}" + (f" | {note}" if note else ""),
    )
    return redirect("staff-order-detail", order_id=order.id)


@portal_login_required
def order_print(request, order_id):
    order = get_object_or_404(
        Order.objects.select_related("customer", "shipping_address").prefetch_related(
            "items"
        ),
        pk=order_id,
    )
    return render(
        request,
        "staff/order_print.html",
        {"order": order, "maps": _maps_links(order)},
    )


@portal_login_required
def reports(request):
    try:
        days = int(request.GET.get("days") or 7)
    except ValueError:
        days = 7
    days = max(1, min(days, 90))
    since = timezone.now() - timedelta(days=days)
    qs = Order.objects.filter(created_at__gte=since)
    paid_statuses = [
        "paid",
        "confirmed",
        "preparing",
        "ready_for_delivery",
        "out_for_delivery",
        "delivered",
    ]
    total_revenue = (
        qs.filter(status__in=paid_statuses).aggregate(s=Sum("total"))["s"]
        or Decimal("0.00")
    )
    by_status = list(qs.values("status").annotate(c=Count("id")).order_by("-c"))
    by_fulfillment = list(
        qs.values("delivery_provider").annotate(c=Count("id")).order_by("-c")
    )
    by_day = list(
        qs.annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(
            orders=Count("id"),
            revenue=Sum("total", filter=models_filter_paid(paid_statuses)),
        )
        .order_by("day")
    )
    return render(
        request,
        "staff/reports.html",
        {
            "nav": "reports",
            "days": days,
            "total_orders": qs.count(),
            "total_revenue": total_revenue,
            "by_status": by_status,
            "by_fulfillment": by_fulfillment,
            "by_day": by_day,
            "is_owner": request.user.is_owner,
        },
    )


def models_filter_paid(paid_statuses):
    from django.db.models import Q

    return Q(status__in=paid_statuses)


@owner_required
@require_http_methods(["GET", "POST"])
def team(request):
    message = ""
    error = ""
    if request.method == "POST":
        action = request.POST.get("action") or "create"
        if action == "create":
            email = (request.POST.get("email") or "").strip().lower()
            first_name = (request.POST.get("first_name") or "").strip()
            last_name = (request.POST.get("last_name") or "").strip()
            password = request.POST.get("password") or ""
            role = request.POST.get("role") or User.ROLE_STAFF
            if role not in (User.ROLE_STAFF, User.ROLE_OWNER):
                role = User.ROLE_STAFF
            if not email or len(password) < 8:
                error = "Email and password (min 8 characters) are required."
            elif User.objects.filter(email__iexact=email).exists():
                error = "A user with that email already exists."
            else:
                username = email.split("@")[0][:20]
                base = username
                n = 1
                while User.objects.filter(username=username).exists():
                    username = f"{base}{n}"
                    n += 1
                u = User.objects.create_user(
                    username=username,
                    email=email,
                    password=password,
                    first_name=first_name,
                    last_name=last_name,
                    role=role,
                    # Staff: portal only (no Django admin). Owner: full admin.
                    is_staff=(role == User.ROLE_OWNER),
                    is_superuser=(role == User.ROLE_OWNER),
                    firebase_uid=None,
                )
                log_staff_action(
                    request,
                    "team_create",
                    object_type="user",
                    object_id=u.pk,
                    detail=f"{email} role={role}",
                )
                message = f"Created {role} account for {email} (username: {username})."
        elif action == "deactivate":
            pk = request.POST.get("user_id")
            target = get_object_or_404(User, pk=pk)
            if target.pk == request.user.pk:
                error = "You cannot deactivate yourself."
            elif target.is_owner and User.objects.filter(role=User.ROLE_OWNER, is_active=True).count() <= 1:
                error = "Cannot deactivate the last owner."
            else:
                target.is_active = False
                target.save(update_fields=["is_active"])
                log_staff_action(
                    request,
                    "team_deactivate",
                    object_type="user",
                    object_id=target.pk,
                    detail=target.email,
                )
                message = f"Deactivated {target.email}."
        elif action == "activate":
            pk = request.POST.get("user_id")
            target = get_object_or_404(User, pk=pk)
            target.is_active = True
            target.save(update_fields=["is_active"])
            log_staff_action(
                request,
                "team_activate",
                object_type="user",
                object_id=target.pk,
                detail=target.email,
            )
            message = f"Activated {target.email}."

    team_users = User.objects.filter(
        role__in=[User.ROLE_STAFF, User.ROLE_OWNER]
    ).order_by("role", "email")
    recent = StaffAuditLog.objects.select_related("actor")[:30]
    return render(
        request,
        "staff/team.html",
        {
            "nav": "team",
            "team_users": team_users,
            "message": message,
            "error": error,
            "is_owner": True,
            "recent_audit": recent,
        },
    )
