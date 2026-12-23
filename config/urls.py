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
from django.conf.urls.static import static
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

_server_media = settings.DEBUG or str(
    __import__('os').environ.get('SERVE_MEDIA', 'true')
).lower() in ('1', 'true', 'yes')
if _server_media:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
