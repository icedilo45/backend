from django.contrib import admin
from django.urls import path, include
from orders.dashboard_views import (
    dashboard as staff_dashboard,
    order_list as staff_order_list,
    order_detail as staff_order_detail,
    order_set_status as staff_order_set_status,
    reports as staff_reports,
)
from django.conf import settings
from django.http import JsonResponse
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


def health(_request):
    """GET /api/health/ — confirms this BF Suma backend is running."""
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
                "/api/docs/",
            ],
        }
    )


urlpatterns = [
    path("admin/", admin.site.urls),
    path("staff/", staff_dashboard, name="staff-dashboard"),
    path("staff/orders/", staff_order_list, name="staff-orders"),
    path("staff/orders/<uuid:order_id>/", staff_order_detail, name="staff-order-detail"),
    path("staff/orders/<uuid:order_id>/status/", staff_order_set_status, name="staff-order-status"),
    path("staff/reports/", staff_reports, name="staff-reports"),
    path("api/health/", health, name="health"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/catalog/", include("catalog.urls")),
    path("api/accounts/", include("accounts.urls")),
    path("api/orders/", include("orders.urls")),
    path("api/payments/", include("payments.urls")),
]

# static() is a no-op when DEBUG=False — use serve() so /media/ works on Render
from django.urls import re_path
from django.views.static import serve as media_serve
import os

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