from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from urllib.parse import quote

from .models import Order, OrderItem, Delivery


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("product_name", "sku", "unit_price", "quantity", "line_total")
    can_delete = False


class DeliveryInline(admin.StackedInline):
    model = Delivery
    extra = 0
    fields = (
        "provider",
        "status",
        "tracking_code",
        "tracking_url",
        "driver_name",
        "driver_phone",
        "notes",
        "estimated_delivery",
        "actual_delivery",
    )


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number",
        "customer_contact",
        "status",
        "delivery_provider",
        "total_display",
        "maps_button",
        "created_at",
    )
    list_filter = ("status", "delivery_provider", "channel", "created_at")
    search_fields = (
        "order_number",
        "customer__email",
        "customer__phone",
        "customer__first_name",
        "customer__last_name",
    )
    list_select_related = ("customer", "shipping_address")
    inlines = [OrderItemInline, DeliveryInline]
    actions = (
        "mark_confirmed",
        "mark_preparing",
        "mark_ready_for_delivery",
        "mark_out_for_delivery",
        "mark_delivered",
    )
    readonly_fields = (
        "order_number",
        "created_at",
        "updated_at",
        "paid_at",
        "maps_button",
        "delivery_latitude",
        "delivery_longitude",
        "customer_contact",
        "address_block",
    )
    fieldsets = (
        (
            "Order",
            {
                "fields": (
                    "order_number",
                    "status",
                    "channel",
                    "delivery_provider",
                    "total",
                    "subtotal",
                    "delivery_fee",
                    "paid_at",
                    "created_at",
                    "updated_at",
                )
            },
        ),
        (
            "Customer & delivery pin (tap Maps to open)",
            {
                "fields": (
                    "customer",
                    "customer_contact",
                    "shipping_address",
                    "address_block",
                    "delivery_latitude",
                    "delivery_longitude",
                    "maps_button",
                    "customer_notes",
                    "delivery_notes",
                )
            },
        ),
        (
            "External tracking",
            {
                "fields": ("external_tracking_code", "external_delivery_url"),
                "classes": ("collapse",),
            },
        ),
    )

    @admin.display(description="Customer")
    def customer_contact(self, obj):
        u = obj.customer
        name = f"{u.first_name} {u.last_name}".strip() or u.email
        phone = u.phone or "—"
        return f"{name} · {phone}"

    @admin.display(description="Total")
    def total_display(self, obj):
        return f"GHS {obj.total}"

    @admin.display(description="Address")
    def address_block(self, obj):
        a = obj.shipping_address
        if not a:
            return "—"
        lines = [a.label, a.street, f"{a.city}, {a.region}"]
        if a.digital_address:
            lines.append(a.digital_address)
        if a.landmark:
            lines.append(f"Landmark: {a.landmark}")
        return mark_safe("<br>".join(lines))

    @admin.display(description="Maps / delivery")
    def maps_button(self, obj):
        """Open GPS in Maps / Waze; copy text for Bolt / Yango."""
        lat = obj.delivery_latitude
        lng = obj.delivery_longitude
        a = obj.shipping_address

        if lat is not None and lng is not None:
            coords = f"{lat},{lng}"
            gmaps = f"https://www.google.com/maps/dir/?api=1&destination={coords}"
            waze = f"https://waze.com/ul?ll={coords}&navigate=yes"
            geo = f"geo:{coords}?q={coords}(Customer)"
            addr_line = f"{a.street}, {a.city}, {a.region}" if a else ""
        elif a:
            q = f"{a.street}, {a.city}, {a.region}"
            q_enc = quote(q)
            coords = q
            gmaps = f"https://www.google.com/maps/dir/?api=1&destination={q_enc}"
            waze = f"https://waze.com/ul?q={q_enc}&navigate=yes"
            geo = f"geo:0,0?q={q_enc}"
            addr_line = q
        else:
            return "No pin or address on this order"

        extra = (
            format_html(
                '<div style="margin-top:6px;color:#475569;font-size:12px;">{}</div>',
                addr_line,
            )
            if addr_line
            else ""
        )

        # Use double quotes only inside HTML attributes to avoid Python quote bugs
        return format_html(
            (
                '<div style="line-height:1.6;max-width:420px;">'
                '<div style="margin-bottom:8px;font-family:monospace;font-size:13px;'
                "background:#F1F5F9;padding:8px 10px;border-radius:6px;\">"
                "<strong>Copy for rider apps:</strong><br>"
                '<input type="text" value="{}" readonly '
                'onclick="this.select();" '
                'style="width:100%;margin-top:4px;padding:6px;border:1px solid #CBD5E1;'
                "border-radius:4px;font-family:monospace;font-size:13px;\" />"
                '<div style="font-size:11px;color:#64748B;margin-top:4px;">'
                "Select the box, then Ctrl+C / long-press copy — paste into Bolt, Yango, etc."
                "</div></div>"
                '<a class="button" href="{}" target="_blank" rel="noopener" '
                'style="display:inline-block;padding:6px 10px;margin:2px 4px 2px 0;'
                "background:#0D9488;color:#fff;border-radius:6px;text-decoration:none;\">"
                "Google Maps</a>"
                '<a class="button" href="{}" target="_blank" rel="noopener" '
                'style="display:inline-block;padding:6px 10px;margin:2px 4px 2px 0;'
                "background:#33CCFF;color:#0F172A;border-radius:6px;text-decoration:none;\">"
                "Waze</a>"
                '<a class="button" href="{}" '
                'style="display:inline-block;padding:6px 10px;margin:2px 4px 2px 0;'
                "background:#334155;color:#fff;border-radius:6px;text-decoration:none;\">"
                "Phone maps (geo)</a>"
                "{}"
                "</div>"
            ),
            coords,
            gmaps,
            waze,
            geo,
            extra,
        )

    def _set_status(self, request, queryset, status):
        terminal = getattr(
            Order, "TERMINAL_STATUSES", frozenset({"delivered", "cancelled", "refunded"})
        )
        updated = 0
        skipped = 0
        for order in queryset:
            if order.status in terminal:
                skipped += 1
                continue
            try:
                order.status = status
                if status == "delivered":
                    from django.utils import timezone

                    if hasattr(order, "delivered_at"):
                        order.delivered_at = timezone.now()
                order.save()
                updated += 1
            except (ValueError, ValidationError):
                skipped += 1
        self.message_user(
            request,
            f"{updated} updated to {status}; {skipped} skipped (final or locked).",
            messages.SUCCESS if updated else messages.WARNING,
        )

    @admin.action(description="Mark confirmed")
    def mark_confirmed(self, request, queryset):
        self._set_status(request, queryset, "confirmed")

    @admin.action(description="Mark preparing")
    def mark_preparing(self, request, queryset):
        self._set_status(request, queryset, "preparing")

    @admin.action(description="Mark ready for delivery")
    def mark_ready_for_delivery(self, request, queryset):
        self._set_status(request, queryset, "ready_for_delivery")

    @admin.action(description="Mark out for delivery")
    def mark_out_for_delivery(self, request, queryset):
        self._set_status(request, queryset, "out_for_delivery")

    @admin.action(description="Mark delivered (locks order)")
    def mark_delivered(self, request, queryset):
        self._set_status(request, queryset, "delivered")

    def save_model(self, request, obj, form, change):
        try:
            super().save_model(request, obj, form, change)
        except ValueError as e:
            raise ValidationError(str(e)) from e


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    list_display = ("order", "provider", "status", "tracking_code", "updated_at")
    list_filter = ("status", "provider")
    search_fields = ("order__order_number", "tracking_code", "driver_phone")
