from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import AuditLog
from .permissions import Capability, Role, capabilities_for

User = get_user_model()


def make_user(username="u", role=Role.CASHIER, password="StrongPass123!", **extra):
    return User.objects.create_user(
        username=username, email=f"{username}@example.com",
        password=password, role=role, **extra
    )


class CapabilityTests(TestCase):
    def test_role_capability_mapping(self):
        cashier = make_user("cash", Role.CASHIER)
        self.assertTrue(cashier.has_capability(Capability.PROCESS_SALES))
        self.assertFalse(cashier.has_capability(Capability.MANAGE_USERS))
        self.assertFalse(cashier.has_capability(Capability.VIEW_REPORTS))

    def test_owner_has_all_capabilities(self):
        owner = make_user("own", Role.OWNER)
        for cap_name in dir(Capability):
            if cap_name.startswith("_"):
                continue
            self.assertTrue(owner.has_capability(getattr(Capability, cap_name)))

    def test_inactive_user_has_no_capabilities(self):
        user = make_user("inactive", Role.MANAGER, is_active=False)
        self.assertFalse(user.has_capability(Capability.MANAGE_INVENTORY))

    def test_stock_clerk_cannot_process_sales(self):
        clerk = make_user("clerk", Role.STOCK_CLERK)
        self.assertIn(Capability.MANAGE_INVENTORY, capabilities_for(Role.STOCK_CLERK))
        self.assertFalse(clerk.has_capability(Capability.PROCESS_SALES))


class PasswordHashingTests(TestCase):
    def test_passwords_are_hashed_with_argon2(self):
        user = make_user("hashme")
        self.assertTrue(user.password.startswith("argon2"))
        self.assertNotIn("StrongPass123!", user.password)


@override_settings(AXES_ENABLED=False)
class AccessControlTests(TestCase):
    def setUp(self):
        self.cashier = make_user("cashier1", Role.CASHIER)
        self.owner = make_user("owner1", Role.OWNER)

    def test_anonymous_redirected_to_login(self):
        resp = self.client.get(reverse("inventory:product_list"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("accounts:login"), resp.url)

    def test_unauthorized_role_gets_403(self):
        self.client.force_login(self.cashier)
        # Cashiers may not manage users.
        resp = self.client.get(reverse("accounts:user_list"))
        self.assertEqual(resp.status_code, 403)

    def test_authorized_role_allowed(self):
        self.client.force_login(self.owner)
        resp = self.client.get(reverse("accounts:user_list"))
        self.assertEqual(resp.status_code, 200)

    def test_cashier_cannot_reach_reports(self):
        self.client.force_login(self.cashier)
        resp = self.client.get(reverse("reports:sales"))
        self.assertEqual(resp.status_code, 403)


@override_settings(AXES_ENABLED=False)
class AuthAuditTests(TestCase):
    def test_successful_login_is_audited(self):
        make_user("logtest", Role.MANAGER, password="StrongPass123!")
        self.client.post(
            reverse("accounts:login"),
            {"username": "logtest", "password": "StrongPass123!"},
        )
        self.assertTrue(
            AuditLog.objects.filter(action=AuditLog.Action.LOGIN, target="logtest").exists()
        )

    def test_failed_login_is_audited(self):
        make_user("logtest2", Role.MANAGER, password="StrongPass123!")
        self.client.post(
            reverse("accounts:login"),
            {"username": "logtest2", "password": "wrong-password"},
        )
        self.assertTrue(
            AuditLog.objects.filter(action=AuditLog.Action.LOGIN_FAILED).exists()
        )


class SecurityHeaderTests(TestCase):
    def test_csp_and_security_headers_present(self):
        resp = self.client.get(reverse("accounts:login"))
        self.assertIn("Content-Security-Policy", resp)
        self.assertIn("default-src 'self'", resp["Content-Security-Policy"])
        self.assertEqual(resp["X-Content-Type-Options"], "nosniff")
        self.assertEqual(resp["X-Frame-Options"], "DENY")

    def test_admin_gets_relaxed_style_policy(self):
        resp = self.client.get("/admin/")  # redirects to login, still passes middleware
        # The CSP header is applied regardless of the redirect.
        self.assertIn("Content-Security-Policy", resp)


class SelfManagementTests(TestCase):
    def test_owner_cannot_demote_self(self):
        owner = make_user("boss", Role.OWNER)
        self.client.force_login(owner)
        resp = self.client.post(
            reverse("accounts:user_update", args=[owner.pk]),
            {
                "username": "boss", "email": "boss@example.com",
                "first_name": "", "last_name": "", "phone": "",
                "role": Role.CASHIER, "is_active": "on",
            },
        )
        self.assertEqual(resp.status_code, 200)  # re-rendered with error
        owner.refresh_from_db()
        self.assertEqual(owner.role, Role.OWNER)
