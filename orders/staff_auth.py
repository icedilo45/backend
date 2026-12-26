"""Staff portal login helpers and permission decorators."""

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponseForbidden


def _client_ip(request):
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def portal_login_required(view):
    """Allow active staff or owner (role or is_staff)."""

    @wraps(view)
    def _wrapped(request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return redirect_to_login(request.get_full_path(), login_url="/staff/login/")
        if not getattr(user, "is_portal_user", False):
            return HttpResponseForbidden(
                "Staff portal access only. Customers use the mobile app."
            )
        return view(request, *args, **kwargs)

    return _wrapped


def owner_required(view):
    @wraps(view)
    def _wrapped(request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return redirect_to_login(request.get_full_path(), login_url="/staff/login/")
        if not getattr(user, "is_owner", False):
            return HttpResponseForbidden("Owner only.")
        return view(request, *args, **kwargs)

    return _wrapped


# Staff may move fulfillment forward only (no cancel/refund, no price edits).
STAFF_STATUS_TRANSITIONS = {
    "paid": ["confirmed", "preparing"],
    "confirmed": ["preparing"],
    "preparing": ["ready_for_delivery"],
    "ready_for_delivery": ["out_for_delivery"],
    "out_for_delivery": ["delivered"],
}

# Owner can also cancel/refund before final states
OWNER_EXTRA_TRANSITIONS = {
    "paid": ["cancelled", "refunded"],
    "confirmed": ["cancelled", "refunded"],
    "preparing": ["cancelled", "refunded"],
    "ready_for_delivery": ["cancelled", "refunded"],
    "out_for_delivery": ["cancelled", "refunded"],
    "pending_payment": ["cancelled"],
}

FINAL_STATUSES = frozenset({"delivered", "cancelled", "refunded"})


def allowed_next_statuses(user, current: str) -> list[str]:
    if current in FINAL_STATUSES:
        return []
    allowed = list(STAFF_STATUS_TRANSITIONS.get(current, []))
    if getattr(user, "is_owner", False):
        for s in OWNER_EXTRA_TRANSITIONS.get(current, []):
            if s not in allowed:
                allowed.append(s)
    return allowed


def log_staff_action(request, action, object_type="", object_id="", detail=""):
    from accounts.models import StaffAuditLog

    StaffAuditLog.objects.create(
        actor=request.user if request.user.is_authenticated else None,
        action=action,
        object_type=object_type,
        object_id=str(object_id) if object_id else "",
        detail=detail[:2000],
        ip_address=_client_ip(request),
    )
