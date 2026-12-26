import config.admin_patch  # noqa: F401 — restrict /admin/ to owners
from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.http import JsonResponse
from django.views.static import serve as media_serve
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
import os

from orders.dashboard_views import (
    staff_login,
    staff_logout,
    dashboard as staff_dashboard,
    order_list as staff_order_list,
    order_detail as staff_order_detail,
    order_set_status as staff_order_set_status,
    order_print as staff_order_print,
    reports as staff_reports,
    team as staff_team,
)


def health(_request):
    return JsonResponse(
        {
            "status": "ok",
            "app": "BF Suma",
            "routes": [
                "/api/catalog/categories/",
                "/api/catalog/products/",
                "/api/accounts/me/",
                "/api/accounts/addresses/",
                "/api/orders/",
                "/api/payments/initialize/",
                "/staff/login/",
                "/api/docs/",
            ],
        }
    )


urlpatterns = [
    path("admin/", admin.site.urls),
    path("staff/login/", staff_login, name="staff-login"),
    path("staff/logout/", staff_logout, name="staff-logout"),
    path("staff/", staff_dashboard, name="staff-dashboard"),
    path("staff/orders/", staff_order_list, name="staff-orders"),
    path("staff/orders/<uuid:order_id>/", staff_order_detail, name="staff-order-detail"),
    path(
        "staff/orders/<uuid:order_id>/status/",
        staff_order_set_status,
        name="staff-order-status",
    ),
    path(
        "staff/orders/<uuid:order_id>/print/",
        staff_order_print,
        name="staff-order-print",
    ),
    path("staff/reports/", staff_reports, name="staff-reports"),
    path("staff/team/", staff_team, name="staff-team"),
    path("api/health/", health, name="health"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/catalog/", include("catalog.urls")),
    path("api/accounts/", include("accounts.urls")),
    path("api/orders/", include("orders.urls")),
    path("api/payments/", include("payments.urls")),
]

_serve_media = settings.DEBUG or os.getenv("SERVE_MEDIA", "true").lower() in (
    "1",
    "true",
    "yes",
)
if _serve_media:
    urlpatterns += [
        re_path(
            r"^media/(?P<path>.*)$",
            media_serve,
            {"document_root": settings.MEDIA_ROOT},
        ),
    ]
