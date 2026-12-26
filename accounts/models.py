from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """
    - Customers (app): Firebase UID + role=customer
    - Staff / Owner (web portal): password login, firebase_uid optional
    """

    ROLE_CUSTOMER = "customer"
    ROLE_STAFF = "staff"
    ROLE_OWNER = "owner"
    ROLE_CHOICES = [
        (ROLE_CUSTOMER, "Customer"),
        (ROLE_STAFF, "Staff"),
        (ROLE_OWNER, "Owner"),
    ]

    firebase_uid = models.CharField(
        max_length=128, unique=True, null=True, blank=True, db_index=True
    )
    phone = models.CharField(max_length=20, blank=True)

    ACCOUNT_TYPES = [
        ("customer", "Customer (B2C)"),
        ("pharmacy", "Pharmacy (B2B)"),
        ("both", "Customer + Pharmacy"),
    ]
    account_type = models.CharField(
        max_length=20, choices=ACCOUNT_TYPES, default="customer"
    )

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default=ROLE_CUSTOMER,
        db_index=True,
        help_text="customer = app shopper; staff/owner = staff portal",
    )

    def __str__(self):
        return self.email or self.username or (self.firebase_uid or str(self.pk))

    @property
    def display_name(self):
        name = f"{self.first_name} {self.last_name}".strip()
        return name or self.email or self.username or (self.firebase_uid or "User")

    @property
    def is_owner(self):
        return self.role == self.ROLE_OWNER or self.is_superuser

    @property
    def is_portal_user(self):
        return self.is_active and (
            self.role in (self.ROLE_STAFF, self.ROLE_OWNER) or self.is_staff
        )


class Address(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="addresses")
    label = models.CharField(max_length=50, default="Home")
    street = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    region = models.CharField(max_length=100)
    digital_address = models.CharField(max_length=50, blank=True)
    landmark = models.CharField(max_length=255, blank=True)
    latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Addresses"
        ordering = ["-is_default", "-created_at"]

    def __str__(self):
        return f"{self.label} – {self.city}, {self.region}"



class PharmacyProfile(models.Model):
    """B2B profile kept for compatibility; not used by staff portal."""

    VERIFICATION_STATUS = [
        ("pending", "Pending review"),
        ("verified", "Verified"),
        ("rejected", "Rejected"),
        ("suspended", "Suspended"),
    ]

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="pharmacy_profile"
    )
    business_name = models.CharField(max_length=255)
    registration_number = models.CharField(max_length=100, blank=True)
    pharmacy_council_license = models.CharField(max_length=100, blank=True)
    fda_related_info = models.TextField(blank=True)
    contact_person = models.CharField(max_length=150, blank=True)
    contact_phone = models.CharField(max_length=20, blank=True)
    tax_id = models.CharField(max_length=50, blank=True)
    verification_status = models.CharField(
        max_length=20, choices=VERIFICATION_STATUS, default="pending"
    )
    is_profile_complete = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Pharmacy Profile (B2B)"
        verbose_name_plural = "Pharmacy Profiles (B2B)"

    def __str__(self):
        return self.business_name


class StaffAuditLog(models.Model):
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name="audit_actions",
    )
    action = models.CharField(max_length=64)
    object_type = models.CharField(max_length=64, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    detail = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} by {self.actor_id} at {self.created_at}"
