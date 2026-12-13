"""
Replace demo catalog with BF Suma products from catalog/data/bf_suma_catalog.json.

Usage:
  python manage.py seed_catalog
  python manage.py seed_catalog --keep-old   # do not deactivate/delete previous products
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db.models import Count

from catalog.models import Category, Product


class Command(BaseCommand):
    help = "Seed BF Suma categories and products (GHS dummy retail prices)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--keep-old",
            action="store_true",
            help="Do not deactivate/remove products that are not in the BF Suma JSON",
        )

    def handle(self, *args, **options):
        data_path = (
            Path(__file__).resolve().parents[2] / "data" / "bf_suma_catalog.json"
        )
        if not data_path.is_file():
            self.stderr.write(self.style.ERROR(f"Missing catalog file: {data_path}"))
            return

        payload = json.loads(data_path.read_text(encoding="utf-8"))
        categories = payload.get("categories") or []
        products = payload.get("products") or []

        self.stdout.write("Loading BF Suma catalog from JSON...")

        if not options["keep_old"]:
            self._clear_demo_catalog()

        cat_by_slug: dict[str, Category] = {}
        created_cats = updated_cats = 0
        for idx, c in enumerate(categories):
            slug = c["slug"]
            defaults = {
                "name": c["name"],
                "description": c.get("description") or "",
                "sort_order": c.get("sort_order", idx),
                "is_active": True,
            }
            cat, created = Category.objects.update_or_create(
                slug=slug,
                defaults=defaults,
            )
            # If slug field was blank historically, also match by name
            if not created and cat.name != c["name"]:
                cat.name = c["name"]
                cat.save(update_fields=["name"])
            cat_by_slug[slug] = cat
            if created:
                created_cats += 1
            else:
                updated_cats += 1

        created_prods = updated_prods = 0
        for p in products:
            cat = cat_by_slug.get(p["category_slug"])
            if not cat:
                self.stderr.write(
                    self.style.WARNING(
                        f"Skip product {p.get('sku')}: unknown category {p.get('category_slug')}"
                    )
                )
                continue

            price = Decimal(str(p.get("price", "0")))
            compare = p.get("compare_at_price")
            compare_dec = Decimal(str(compare)) if compare not in (None, "") else None
            unit = p.get("pack_size") or p.get("unit") or "unit"
            short = (p.get("short_description") or "")[:300]
            description = p.get("description") or short

            defaults = {
                "category": cat,
                "name": p["name"],
                "price": price,
                "compare_at_price": compare_dec,
                "wholesale_price": None,
                "unit": unit[:40],
                "min_order_qty": 1,
                "stock_quantity": int(p.get("stock_quantity") or 50),
                "short_description": short,
                "description": description,
                "manufacturer": "BF Suma",
                "country_of_origin": "USA / Hong Kong (imported)",
                "is_active": True,
            }
            obj, created = Product.objects.update_or_create(
                sku=p["sku"],
                defaults=defaults,
            )
            # ensure slug stays stable when name changes
            if not obj.slug:
                obj.save()
            if created:
                created_prods += 1
            else:
                updated_prods += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"BF Suma seed done. "
                f"Categories +{created_cats}/~{updated_cats}, "
                f"Products +{created_prods}/~{updated_prods}."
            )
        )
        self.stdout.write(
            "Prices are dummy GHS values — update in Admin or JSON before go-live."
        )
        self.stdout.write(
            "Upload pack photos in Admin → Products (image_hint is only a note in JSON)."
        )

    def _clear_demo_catalog(self):
        """
        Remove or deactivate old demo products.
        Products linked to OrderItem cannot be deleted (PROTECT) → deactivate.
        """
        try:
            from orders.models import OrderItem

            referenced = set(
                OrderItem.objects.values_list("product_id", flat=True).distinct()
            )
        except Exception:
            referenced = set()

        qs = Product.objects.all()
        deletable = qs.exclude(id__in=referenced) if referenced else qs
        deleted_count, _ = deletable.delete()
        deactivated = 0
        if referenced:
            deactivated = Product.objects.filter(id__in=referenced).update(
                is_active=False
            )

        # Drop empty categories (no products left)
        empty_cats = Category.objects.annotate(n=Count("products")).filter(n=0)
        empty_deleted, _ = empty_cats.delete()

        # Deactivate leftover categories that still have only inactive products
        Category.objects.exclude(
            id__in=Product.objects.filter(is_active=True).values_list(
                "category_id", flat=True
            )
        ).update(is_active=False)

        self.stdout.write(
            f"Cleared demo catalog: deleted {deleted_count} products, "
            f"deactivated {deactivated} (in orders), "
            f"removed {empty_deleted} empty categories."
        )
