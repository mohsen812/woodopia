from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from rest_framework.test import APITestCase

from organizations.models import (
    Membership,
    Organization,
    OrganizationRole,
)

from .models import Notification, NotificationRecipient
from .services import get_recipient_queryset


User = get_user_model()


class MembershipScopedNotificationAPITests(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="notification_user",
            email="notification@example.com",
            password="testpass123",
        )

        self.customer_org = Organization.objects.create(
            name="Notification Customer Workspace",
            organization_type="customer",
            owner=self.user,
            status="active",
        )

        self.workshop_org = Organization.objects.create(
            name="Notification Workshop Workspace",
            organization_type="workshop",
            owner=self.user,
            status="active",
        )

        self.customer_role = OrganizationRole.objects.create(
            name="owner",
            organization_type="customer",
        )

        self.workshop_role = OrganizationRole.objects.create(
            name="owner",
            organization_type="workshop",
        )

        self.customer_membership = Membership.objects.create(
            user=self.user,
            organization=self.customer_org,
            role_fk=self.customer_role,
            status="active",
        )

        self.workshop_membership = Membership.objects.create(
            user=self.user,
            organization=self.workshop_org,
            role_fk=self.workshop_role,
            status="active",
        )

        self.notification = Notification.objects.create(
            title="Membership scoped notification",
            message="This notification belongs to two workspaces.",
        )

        self.customer_recipient = NotificationRecipient.objects.create(
            notification=self.notification,
            user=self.user,
            membership=self.customer_membership,
        )

        self.workshop_recipient = NotificationRecipient.objects.create(
            notification=self.notification,
            user=self.user,
            membership=self.workshop_membership,
        )

        self.legacy_recipient = NotificationRecipient.objects.create(
            notification=self.notification,
            user=self.user,
            membership=None,
        )

        self.client.force_authenticate(user=self.user)

    def set_active_membership(self, membership):
        session = self.client.session
        session["active_membership_id"] = membership.id
        session.save()

    def test_all_audience_targets_each_active_membership(self):
        memberships = get_recipient_queryset("all")

        self.assertEqual(
            set(memberships.values_list("pk", flat=True)),
            {
                self.customer_membership.pk,
                self.workshop_membership.pk,
            },
        )

    def test_selected_audience_targets_all_memberships_of_selected_user(self):
        memberships = get_recipient_queryset(
            "selected",
            [str(self.user.pk)],
        )

        self.assertEqual(
            set(memberships.values_list("pk", flat=True)),
            {
                self.customer_membership.pk,
                self.workshop_membership.pk,
            },
        )

    def test_customer_and_workshop_audiences_are_separated(self):
        customer_memberships = get_recipient_queryset("customer")
        workshop_memberships = get_recipient_queryset("workshop")

        self.assertEqual(
            list(customer_memberships.values_list("pk", flat=True)),
            [self.customer_membership.pk],
        )
        self.assertEqual(
            list(workshop_memberships.values_list("pk", flat=True)),
            [self.workshop_membership.pk],
        )

    def test_operations_send_creates_one_recipient_per_membership(self):
        operations_group, _ = Group.objects.get_or_create(
            name="FEEMAAS Operations",
        )
        self.user.groups.add(operations_group)

        self.client.force_authenticate(user=None)
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("operations:notifications"),
            {
                "title": "Operations dispatch test",
                "message": "Membership dispatch verification.",
                "audience": "all",
            },
        )

        self.assertEqual(response.status_code, 302)

        notification = Notification.objects.get(
            title="Operations dispatch test",
        )
        recipients = list(
            NotificationRecipient.objects.filter(
                notification=notification,
            ).order_by("membership_id")
        )

        self.assertEqual(len(recipients), 2)
        self.assertEqual(
            {recipient.membership_id for recipient in recipients},
            {
                self.customer_membership.pk,
                self.workshop_membership.pk,
            },
        )
        for recipient in recipients:
            self.assertEqual(
                recipient.user_id,
                recipient.membership.user_id,
            )

    def test_list_shows_only_active_workspace_recipients(self):
        self.set_active_membership(self.customer_membership)

        response = self.client.get("/api/notifications/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["unread_count"], 1)
        self.assertEqual(
            [item["id"] for item in response.data["results"]],
            [self.customer_recipient.id],
        )

        self.assertNotIn(
            self.workshop_recipient.id,
            [item["id"] for item in response.data["results"]],
        )
        self.assertNotIn(
            self.legacy_recipient.id,
            [item["id"] for item in response.data["results"]],
        )

    def test_marking_read_in_one_workspace_does_not_affect_another(self):
        self.set_active_membership(self.customer_membership)

        response = self.client.post(
            "/api/notifications/{}/read/".format(
                self.customer_recipient.id
            )
        )

        self.assertEqual(response.status_code, 200)

        self.customer_recipient.refresh_from_db()
        self.workshop_recipient.refresh_from_db()

        self.assertIsNotNone(self.customer_recipient.read_at)
        self.assertIsNone(self.workshop_recipient.read_at)

    def test_mark_all_read_affects_only_active_workspace(self):
        self.set_active_membership(self.customer_membership)

        response = self.client.post(
            "/api/notifications/read-all/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["updated_count"], 1)

        self.customer_recipient.refresh_from_db()
        self.workshop_recipient.refresh_from_db()
        self.legacy_recipient.refresh_from_db()

        self.assertIsNotNone(self.customer_recipient.read_at)
        self.assertIsNone(self.workshop_recipient.read_at)
        self.assertIsNone(self.legacy_recipient.read_at)

    def test_other_workspace_recipient_cannot_be_marked_read(self):
        self.set_active_membership(self.customer_membership)

        response = self.client.post(
            "/api/notifications/{}/read/".format(
                self.workshop_recipient.id
            )
        )

        self.assertEqual(response.status_code, 404)

        self.workshop_recipient.refresh_from_db()
        self.assertIsNone(self.workshop_recipient.read_at)

    def test_api_requires_active_membership_in_session(self):
        response = self.client.get("/api/notifications/")

        self.assertEqual(response.status_code, 403)

        read_all_response = self.client.post(
            "/api/notifications/read-all/"
        )

        self.assertEqual(read_all_response.status_code, 403)

    def test_api_rejects_membership_in_inactive_organization(self):
        self.customer_org.status = "suspended"
        self.customer_org.save(update_fields=["status"])

        self.set_active_membership(self.customer_membership)

        response = self.client.get("/api/notifications/")

        self.assertEqual(response.status_code, 403)
