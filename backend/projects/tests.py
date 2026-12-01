from django.contrib.auth import get_user_model
from django.test import TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from django.utils import timezone
from datetime import timedelta
from unittest.mock import patch

from tenders.models import (
    Tender,
    TenderRound,
    Bid,
    TenderParticipant,
)

from organizations.models import (
    Membership,
    Organization,
    OrganizationRole,
)

from .models import (
    Project,
    ProjectItem,
    ProjectZone,
    ProjectVisual,
    ProjectAttachment,
    ProjectActivity,
    ProjectDesignerInvitation,
    ProjectDesignerParticipation,
)


User = get_user_model()

from .activity_service import create_project_activity
from .services import (
    claim_project,
    send_project_to_consultant,
    view_designer_invitation,
    reject_designer_invitation,
    accept_designer_invitation,
)


class ProjectCreateTests(TestCase):

    def setUp(self):

        self.client = APIClient()

        self.user = User.objects.create_user(
            username="customer_user",
            email="customer@example.com",
            password="testpass123",
        )

        self.other_user = User.objects.create_user(
            username="other_user",
            email="other@example.com",
            password="testpass123",
        )

        self.customer = Organization.objects.create(
            name="Test Customer",
            organization_type="customer",
            status="active",
            owner=self.user,
        )

        self.workshop = Organization.objects.create(
            name="Test Workshop",
            organization_type="workshop",
            status="active",
            owner=self.user,
        )

        self.customer_role = OrganizationRole.objects.create(
            name="owner",
            organization_type="customer",
        )

        Membership.objects.create(
            user=self.user,
            organization=self.customer,
            role_fk=self.customer_role,
            status="active",
        )


    def project_payload(self):

        return {
            "title": "Test Dining Table",
            "description": "A test project",
            "estimated_budget": "150000000",
            "required_delivery_days": 20,
            "location": "Tehran",
            "capacity_slot": 1,
        }


    def test_customer_can_create_project(self):

        self.client.force_authenticate(
            user=self.user
        )

        response = self.client.post(
            "/api/projects/",
            self.project_payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        project = Project.objects.get(
            id=response.data["id"]
        )

        self.assertEqual(
            project.customer,
            self.customer,
        )

        self.assertEqual(
            project.created_by,
            self.user,
        )

        self.assertEqual(
            project.status,
            "draft",
        )

        activity = ProjectActivity.objects.get(
            project=project,
            event_type="project.created",
        )

        self.assertEqual(activity.actor, self.user)

        membership = Membership.objects.get(
            user=self.user,
            organization=self.customer,
            status="active",
        )

        actor_context = activity.metadata["actor_context"]

        self.assertEqual(
            actor_context["membership_id"],
            membership.pk,
        )
        self.assertEqual(
            actor_context["role"],
            self.customer_role.name,
        )
        self.assertEqual(
            actor_context["organization_id"],
            self.customer.pk,
        )
        self.assertEqual(
            actor_context["organization_name"],
            self.customer.name,
        )
        self.assertEqual(
            actor_context["organization_type"],
            "customer",
        )


    def test_project_initial_structure_is_created(self):

        self.client.force_authenticate(
            user=self.user
        )

        response = self.client.post(
            "/api/projects/",
            self.project_payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        project = Project.objects.get(
            id=response.data["id"]
        )

        self.assertEqual(
            ProjectItem.objects.filter(
                project=project
            ).count(),
            1,
        )

        self.assertEqual(
            ProjectZone.objects.filter(
                project=project
            ).count(),
            1,
        )

        self.assertEqual(
            ProjectVisual.objects.filter(
                project=project
            ).count(),
            1,
        )


    def test_client_cannot_spoof_customer(self):

        self.client.force_authenticate(
            user=self.user
        )

        payload = self.project_payload()

        payload["customer"] = self.workshop.id

        response = self.client.post(
            "/api/projects/",
            payload,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        project = Project.objects.get(
            id=response.data["id"]
        )

        self.assertEqual(
            project.customer,
            self.customer,
        )


    def test_client_cannot_spoof_created_by(self):

        self.client.force_authenticate(
            user=self.user
        )

        payload = self.project_payload()

        payload["created_by"] = self.other_user.id

        response = self.client.post(
            "/api/projects/",
            payload,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        project = Project.objects.get(
            id=response.data["id"]
        )

        self.assertEqual(
            project.created_by,
            self.user,
        )


    def test_client_cannot_set_status(self):

        self.client.force_authenticate(
            user=self.user
        )

        payload = self.project_payload()

        payload["status"] = "completed"

        response = self.client.post(
            "/api/projects/",
            payload,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        project = Project.objects.get(
            id=response.data["id"]
        )

        self.assertEqual(
            project.status,
            "draft",
        )


    def test_non_customer_workspace_cannot_create_project(self):

        workshop_user = User.objects.create_user(
            username="workshop_user",
            email="workshop@example.com",
            password="testpass123",
        )

        Membership.objects.create(
            user=workshop_user,
            organization=self.workshop,
            status="active",
        )

        self.client.force_authenticate(
            user=workshop_user
        )

        response = self.client.post(
            "/api/projects/",
            self.project_payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code,
            400,
        )

        self.assertEqual(
            Project.objects.count(),
            0,
        )


    def test_user_without_customer_workspace_cannot_create_project(self):

        self.client.force_authenticate(
            user=self.other_user
        )

        response = self.client.post(
            "/api/projects/",
            self.project_payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code,
            400,
        )

        self.assertEqual(
            Project.objects.count(),
            0,
        )


    def test_inactive_customer_workspace_cannot_create_project(self):

        Membership.objects.filter(
            user=self.user,
            organization=self.customer,
        ).update(
            status="inactive"
        )

        self.client.force_authenticate(
            user=self.user
        )

        response = self.client.post(
            "/api/projects/",
            self.project_payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code,
            400,
        )

        self.assertEqual(
            Project.objects.count(),
            0,
        )


    def test_multiple_customer_workspaces_are_rejected(self):

        second_customer = Organization.objects.create(
            name="Second Customer",
            organization_type="customer",
            status="active",
            owner=self.user,
        )

        Membership.objects.create(
            user=self.user,
            organization=second_customer,
            status="active",
        )

        self.client.force_authenticate(
            user=self.user
        )

        response = self.client.post(
            "/api/projects/",
            self.project_payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code,
            400,
        )

        self.assertEqual(
            Project.objects.count(),
            0,
        )

    def test_customer_sees_own_projects_only(self):

        self.client.force_authenticate(
            user=self.user
        )

        own_project = Project.objects.create(
            title="Own Project",
            description="Customer own project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        response = self.client.get(
            "/api/projects/"
        )


        self.assertEqual(
            response.status_code,
            200,
        )

        project_ids = [
            project["id"]
            for project in response.data
        ]

        self.assertIn(
            own_project.id,
            project_ids,
        )


    def test_customer_cannot_see_other_customer_projects(self):

        second_customer_user = User.objects.create_user(
            username="second_customer",
            email="second_customer@example.com",
            password="testpass123",
        )

        second_customer = Organization.objects.create(
            name="Second Customer",
            organization_type="customer",
            status="active",
            owner=second_customer_user,
        )

        Membership.objects.create(
            user=second_customer_user,
            organization=second_customer,
            status="active",
        )

        other_project = Project.objects.create(
            title="Other Customer Project",
            description="Should not be visible",
            customer=second_customer,
            created_by=second_customer_user,
            status="draft",
        )

        self.client.force_authenticate(
            user=self.user
        )

        response = self.client.get(
            "/api/projects/"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        project_ids = [
            project["id"]
            for project in response.data
        ]

        self.assertNotIn(
            other_project.id,
            project_ids,
        )


    def test_workshop_cannot_see_customer_projects(self):

        customer_project = Project.objects.create(
            title="Customer Project",
            description="Private customer project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        workshop_user = User.objects.create_user(
            username="workshop_viewer",
            email="workshop_viewer@example.com",
            password="testpass123",
        )

        Membership.objects.create(
            user=workshop_user,
            organization=self.workshop,
            status="active",
        )

        self.client.force_authenticate(
            user=workshop_user
        )

        response = self.client.get(
            "/api/projects/"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        project_ids = [
            project["id"]
            for project in response.data
        ]

        self.assertNotIn(
            customer_project.id,
            project_ids,
        )


    def test_user_without_customer_workspace_sees_no_projects(self):

        customer_project = Project.objects.create(
            title="Customer Project",
            description="Private customer project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        self.client.force_authenticate(
            user=self.other_user
        )

        response = self.client.get(
            "/api/projects/"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        project_ids = [
            project["id"]
            for project in response.data
        ]

        self.assertNotIn(
            customer_project.id,
            project_ids,
        )
        


    def test_customer_can_see_own_project_detail(self):

        project = Project.objects.create(
            title="Own Detail Project",
            description="Customer own project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        self.client.force_authenticate(
            user=self.user
        )

        response = self.client.get(
            "/api/projects/{}/".format(project.id)
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            response.data["id"],
            project.id,
        )


    def test_customer_cannot_see_other_customer_project_detail(self):

        second_customer_user = User.objects.create_user(
            username="detail_other_customer",
            email="detail_other@example.com",
            password="testpass123",
        )

        second_customer = Organization.objects.create(
            name="Detail Other Customer",
            organization_type="customer",
            status="active",
            owner=second_customer_user,
        )

        Membership.objects.create(
            user=second_customer_user,
            organization=second_customer,
            status="active",
        )

        other_project = Project.objects.create(
            title="Other Customer Detail Project",
            description="Should not be visible",
            customer=second_customer,
            created_by=second_customer_user,
            status="draft",
        )

        self.client.force_authenticate(
            user=self.user
        )

        response = self.client.get(
            "/api/projects/{}/".format(other_project.id)
        )

        self.assertEqual(
            response.status_code,
            404,
        )


    def test_workshop_cannot_see_customer_project_detail(self):

        project = Project.objects.create(
            title="Workshop Hidden Project",
            description="Customer project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        workshop_user = User.objects.create_user(
            username="detail_workshop",
            email="detail_workshop@example.com",
            password="testpass123",
        )

        Membership.objects.create(
            user=workshop_user,
            organization=self.workshop,
            status="active",
        )

        self.client.force_authenticate(
            user=workshop_user
        )

        response = self.client.get(
            "/api/projects/{}/".format(project.id)
        )

        self.assertEqual(
            response.status_code,
            404,
        )


    def test_user_without_customer_workspace_cannot_see_project_detail(self):

        project = Project.objects.create(
            title="No Workspace Project",
            description="Customer project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        self.client.force_authenticate(
            user=self.other_user
        )

        response = self.client.get(
            "/api/projects/{}/".format(project.id)
        )

        self.assertEqual(
            response.status_code,
            404,
        )


    def test_customer_can_list_own_project_attachments(self):

        project = Project.objects.create(
            title="Own Attachment Project",
            description="Customer own project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        ProjectAttachment.objects.create(
            project=project,
            uploaded_by=self.user,
            file="projects/test.txt",
            file_type="document",
            title="Test Document",
        )

        self.client.force_authenticate(
            user=self.user
        )

        response = self.client.get(
            "/api/projects/{}/attachments/".format(project.id)
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            len(response.data),
            1,
        )


    def test_customer_cannot_list_other_customer_attachments(self):

        second_customer_user = User.objects.create_user(
            username="attachment_other_customer",
            email="attachment_other@example.com",
            password="testpass123",
        )

        second_customer = Organization.objects.create(
            name="Attachment Other Customer",
            organization_type="customer",
            status="active",
            owner=second_customer_user,
        )

        Membership.objects.create(
            user=second_customer_user,
            organization=second_customer,
            status="active",
        )

        other_project = Project.objects.create(
            title="Other Attachment Project",
            customer=second_customer,
            created_by=second_customer_user,
            status="draft",
        )

        ProjectAttachment.objects.create(
            project=other_project,
            uploaded_by=second_customer_user,
            file="projects/other.txt",
            file_type="document",
            title="Other Document",
        )

        self.client.force_authenticate(
            user=self.user
        )

        response = self.client.get(
            "/api/projects/{}/attachments/".format(
                other_project.id
            )
        )

        self.assertEqual(
            response.status_code,
            404,
        )


    def test_workshop_cannot_list_customer_attachments(self):

        project = Project.objects.create(
            title="Workshop Hidden Attachment Project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        ProjectAttachment.objects.create(
            project=project,
            uploaded_by=self.user,
            file="projects/customer.txt",
            file_type="document",
            title="Customer Document",
        )

        workshop_user = User.objects.create_user(
            username="attachment_workshop",
            email="attachment_workshop@example.com",
            password="testpass123",
        )

        Membership.objects.create(
            user=workshop_user,
            organization=self.workshop,
            status="active",
        )

        self.client.force_authenticate(
            user=workshop_user
        )

        response = self.client.get(
            "/api/projects/{}/attachments/".format(
                project.id
            )
        )

        self.assertEqual(
            response.status_code,
            404,
        )


    def test_customer_can_upload_attachment_to_own_project(self):

        project = Project.objects.create(
            title="Own Upload Project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        self.client.force_authenticate(
            user=self.user
        )
        
        uploaded_file = SimpleUploadedFile(
            "upload.txt",
            b"test file content",
            content_type="text/plain",
        )
        
        response = self.client.post(
            "/api/projects/{}/attachments/".format(
                project.id
            ),
            {
                "file": uploaded_file,
                "file_type": "document",
                "title": "Uploaded Document",
            },
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        attachment = ProjectAttachment.objects.get(
            project=project
        )

        self.assertEqual(
            attachment.project,
            project,
        )


    def test_workshop_upload_activity_records_membership_context(self):
        project = Project.objects.create(
            title="Workshop Audit Upload Project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        tender = Tender.objects.create(
            project=project,
            title="Workshop Audit Tender",
        )

        TenderParticipant.objects.create(
            tender=tender,
            organization=self.workshop,
        )

        workshop_user = User.objects.create_user(
            username="audit_workshop_user",
            email="audit_workshop@example.com",
            password="testpass123",
        )

        workshop_role = OrganizationRole.objects.create(
            name="workshop",
            organization_type="workshop",
        )

        membership = Membership.objects.create(
            user=workshop_user,
            organization=self.workshop,
            role_fk=workshop_role,
            status="active",
        )

        self.client.force_authenticate(user=workshop_user)

        uploaded_file = SimpleUploadedFile(
            "workshop-audit.txt",
            b"workshop audit content",
            content_type="text/plain",
        )

        response = self.client.post(
            "/api/projects/{}/attachments/".format(project.id),
            {
                "file": uploaded_file,
                "file_type": "document",
                "title": "Workshop Audit Document",
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 201)

        attachment = ProjectAttachment.objects.get(
            project=project,
            uploaded_by=workshop_user,
        )
        activity = ProjectActivity.objects.get(
            project=project,
            event_type="project.attachment_uploaded",
        )

        self.assertEqual(attachment.owner_role, "workshop")
        self.assertEqual(activity.actor, workshop_user)
        self.assertEqual(activity.metadata["owner_role"], "workshop")
        self.assertEqual(
            activity.metadata["actor_context"]["membership_id"],
            membership.pk,
        )
        self.assertEqual(
            activity.metadata["actor_context"]["organization_id"],
            self.workshop.pk,
        )

    def test_customer_upload_activity_records_membership_context(self):
        project = Project.objects.create(
            title="Audit Upload Project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        self.client.force_authenticate(user=self.user)

        uploaded_file = SimpleUploadedFile(
            "audit-upload.txt",
            b"audit upload content",
            content_type="text/plain",
        )

        response = self.client.post(
            "/api/projects/{}/attachments/".format(project.id),
            {
                "file": uploaded_file,
                "file_type": "document",
                "title": "Audit Upload",
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 201)

        activity = ProjectActivity.objects.get(
            project=project,
            event_type="project.attachment_uploaded",
        )
        membership = Membership.objects.get(
            user=self.user,
            organization=self.customer,
            status="active",
        )

        self.assertEqual(activity.actor, self.user)
        self.assertEqual(
            activity.metadata["actor_context"]["membership_id"],
            membership.pk,
        )
        self.assertEqual(
            activity.metadata["actor_context"]["role"],
            self.customer_role.name,
        )
        self.assertEqual(
            activity.metadata["actor_context"]["organization_id"],
            self.customer.pk,
        )

    def test_customer_upload_with_multiple_memberships_does_not_guess_context(self):
        project = Project.objects.create(
            title="Ambiguous Audit Upload Project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        Membership.objects.create(
            user=self.user,
            organization=self.customer,
            role_fk=self.customer_role,
            status="active",
        )

        self.client.force_authenticate(user=self.user)

        uploaded_file = SimpleUploadedFile(
            "ambiguous-upload.txt",
            b"ambiguous upload content",
            content_type="text/plain",
        )

        response = self.client.post(
            "/api/projects/{}/attachments/".format(project.id),
            {
                "file": uploaded_file,
                "file_type": "document",
                "title": "Ambiguous Upload",
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 201)

        activity = ProjectActivity.objects.get(
            project=project,
            event_type="project.attachment_uploaded",
        )

        self.assertEqual(activity.actor, self.user)
        self.assertNotIn("actor_context", activity.metadata)

    def test_customer_attachment_delete_records_membership_context(self):
        project = Project.objects.create(
            title="Audit Delete Project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        attachment = ProjectAttachment.objects.create(
            project=project,
            uploaded_by=self.user,
            file="projects/audit-delete.txt",
            file_type="document",
            title="Audit Delete",
            owner_role="customer",
        )

        self.client.force_authenticate(user=self.user)

        response = self.client.delete(
            "/api/projects/{}/attachments/{}/delete/".format(
                project.id,
                attachment.pk,
            )
        )

        self.assertEqual(response.status_code, 204)

        self.assertFalse(
            ProjectAttachment.objects.filter(pk=attachment.pk).exists()
        )

        activity = ProjectActivity.objects.get(
            project=project,
            event_type="project.attachment_deleted",
        )
        membership = Membership.objects.get(
            user=self.user,
            organization=self.customer,
            status="active",
        )

        self.assertEqual(activity.actor, self.user)
        self.assertEqual(
            activity.metadata["actor_context"]["membership_id"],
            membership.pk,
        )
        self.assertEqual(
            activity.metadata["attachment_id"],
            attachment.pk,
        )

    def test_workshop_attachment_delete_records_membership_context(self):
        project = Project.objects.create(
            title="Workshop Audit Delete Project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        tender = Tender.objects.create(
            project=project,
            title="Workshop Delete Audit Tender",
        )
        TenderParticipant.objects.create(
            tender=tender,
            organization=self.workshop,
        )

        workshop_user = User.objects.create_user(
            username="workshop_delete_audit",
            password="test-password",
        )
        workshop_role = OrganizationRole.objects.create(
            name="workshop",
            organization_type="workshop",
        )
        membership = Membership.objects.create(
            user=workshop_user,
            organization=self.workshop,
            role_fk=workshop_role,
            status="active",
        )

        attachment = ProjectAttachment.objects.create(
            project=project,
            uploaded_by=workshop_user,
            file="projects/workshop-audit-delete.txt",
            file_type="document",
            title="Workshop Delete Audit",
            owner_role="workshop",
        )

        self.client.force_authenticate(user=workshop_user)

        response = self.client.delete(
            "/api/projects/{}/attachments/{}/workshop-delete/".format(
                project.id,
                attachment.pk,
            )
        )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(
            ProjectAttachment.objects.filter(pk=attachment.pk).exists()
        )

        activity = ProjectActivity.objects.get(
            project=project,
            event_type="project.attachment_deleted",
        )

        self.assertEqual(activity.actor, workshop_user)
        self.assertEqual(
            activity.metadata["actor_context"]["membership_id"],
            membership.pk,
        )
        self.assertEqual(
            activity.metadata["actor_context"]["organization_id"],
            self.workshop.pk,
        )
        self.assertEqual(activity.metadata["owner_role"], "workshop")
        self.assertEqual(activity.metadata["attachment_id"], attachment.pk)

    def test_customer_cannot_upload_attachment_to_other_project(self):

        second_customer_user = User.objects.create_user(
            username="attachment_upload_other",
            email="attachment_upload_other@example.com",
            password="testpass123",
        )

        second_customer = Organization.objects.create(
            name="Attachment Upload Other Customer",
            organization_type="customer",
            status="active",
            owner=second_customer_user,
        )

        Membership.objects.create(
            user=second_customer_user,
            organization=second_customer,
            status="active",
        )

        other_project = Project.objects.create(
            title="Protected Upload Project",
            customer=second_customer,
            created_by=second_customer_user,
            status="draft",
        )

        self.client.force_authenticate(
            user=self.user
        )
        uploaded_file = SimpleUploadedFile(
            "hacked.txt",
            b"should not be uploaded",
            content_type="text/plain",
        )
        response = self.client.post(
            "/api/projects/{}/attachments/".format(
                other_project.id
            ),
            {
                "file": uploaded_file,
                "file_type": "document",
                "title": "Should Not Upload",
            },
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            404,
        )

        self.assertFalse(
            ProjectAttachment.objects.filter(
                project=other_project
            ).exists()
        )
    def test_project_title_is_required(self):

        self.client.force_authenticate(
            user=self.user
        )

        payload = {
            "description": "Project without title",
        }

        response = self.client.post(
            "/api/projects/",
            payload,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            400,
        )

        self.assertIn(
            "title",
            response.data,
        )


    def test_customer_can_create_project_without_optional_fields(self):

        self.client.force_authenticate(
            user=self.user
        )

        payload = {
            "title": "Minimal Customer Project",
        }

        response = self.client.post(
            "/api/projects/",
            payload,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        project = Project.objects.get(
            id=response.data["id"]
        )

        self.assertEqual(
            project.title,
            "Minimal Customer Project",
        )

        self.assertEqual(
            project.description,
            "",
        )

        self.assertIsNone(
            project.estimated_budget,
        )

        self.assertIsNone(
            project.required_delivery_days,
        )

        self.assertEqual(
            project.status,
            "draft",
        )

        self.assertEqual(
            project.customer,
            self.customer,
        )

        self.assertEqual(
            project.created_by,
            self.user,
        )


    def test_customer_cannot_set_location_during_create(self):

        self.client.force_authenticate(
            user=self.user
        )

        payload = {
            "title": "Location Protected Project",
            "location": "Tehran",
        }

        response = self.client.post(
            "/api/projects/",
            payload,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        project = Project.objects.get(
            id=response.data["id"]
        )

        self.assertEqual(
            project.location,
            "",
        )


    def test_customer_can_create_project_with_optional_business_fields(self):

        self.client.force_authenticate(
            user=self.user
        )

        payload = {
            "title": "Full Customer Project",
            "description": "Dining table project",
            "estimated_budget": "150000000",
            "required_delivery_days": 30,
        }

        response = self.client.post(
            "/api/projects/",
            payload,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        project = Project.objects.get(
            id=response.data["id"]
        )

        self.assertEqual(
            project.title,
            "Full Customer Project",
        )

        self.assertEqual(
            project.description,
            "Dining table project",
        )

        self.assertEqual(
            str(project.estimated_budget),
            "150000000.00",
        )

        self.assertEqual(
            project.required_delivery_days,
            30,
        )


    def test_customer_cannot_spoof_internal_capacity_slot(self):

        self.client.force_authenticate(
            user=self.user
        )

        payload = {
            "title": "Capacity Protected Project",
            "capacity_slot": 999,
        }

        response = self.client.post(
            "/api/projects/",
            payload,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        project = Project.objects.get(
            id=response.data["id"]
        )

        visual = ProjectVisual.objects.get(
            project=project
        )

        self.assertEqual(
            visual.visual_data["capacity_slot"],
            999,
        )


    def test_attachment_upload_does_not_allow_uploaded_by_spoofing(self):

        project = Project.objects.create(
            title="Attachment Security Project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        self.client.force_authenticate(
            user=self.user
        )

        uploaded_file = SimpleUploadedFile(
            "secure.txt",
            b"secure attachment",
            content_type="text/plain",
        )

        response = self.client.post(
            "/api/projects/{}/attachments/".format(
                project.id
            ),
            {
                "file": uploaded_file,
                "title": "Secure Attachment",
                "uploaded_by": self.other_user.id,
            },
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        attachment = ProjectAttachment.objects.get(
            project=project
        )

        self.assertEqual(
            attachment.uploaded_by,
            self.user,
        )


    def test_attachment_file_type_is_optional_for_customer(self):

        project = Project.objects.create(
            title="Generic Attachment Project",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        self.client.force_authenticate(
            user=self.user
        )

        uploaded_file = SimpleUploadedFile(
            "generic.txt",
            b"generic attachment",
            content_type="text/plain",
        )

        response = self.client.post(
            "/api/projects/{}/attachments/".format(
                project.id
            ),
            {
                "file": uploaded_file,
                "title": "Generic Attachment",
            },
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        attachment = ProjectAttachment.objects.get(
            project=project
        )

        self.assertEqual(
            attachment.file_type,
            "other",
        )

        self.assertEqual(
            attachment.uploaded_by,
            self.user,
        )

class ProjectDesignerAttachmentAPITests(TestCase):

    def setUp(self):
        self.client = APIClient()

        self.customer_user = User.objects.create_user(
            username="designer_api_customer",
            email="designer_api_customer@example.test",
            password="testpass123",
        )
        self.designer_user = User.objects.create_user(
            username="designer_api_user",
            email="designer_api_user@example.test",
            password="testpass123",
        )
        self.other_designer_user = User.objects.create_user(
            username="designer_api_other",
            email="designer_api_other@example.test",
            password="testpass123",
        )

        self.customer = Organization.objects.create(
            name="Designer API Customer",
            organization_type="customer",
            status="active",
            owner=self.customer_user,
        )
        self.project = Project.objects.create(
            title="Designer API Attachment Project",
            description="Project for designer attachment API tests",
            customer=self.customer,
            created_by=self.customer_user,
            status="draft",
        )

        self.designer_role = OrganizationRole.objects.create(
            name="designer",
            organization_type="designer",
        )

        self.designer_organization = Organization.objects.create(
            name="Designer API Studio",
            organization_type="designer",
            status="active",
            owner=self.designer_user,
        )
        self.other_designer_organization = Organization.objects.create(
            name="Other Designer API Studio",
            organization_type="designer",
            status="active",
            owner=self.other_designer_user,
        )

        self.designer_membership = Membership.objects.create(
            user=self.designer_user,
            organization=self.designer_organization,
            role_fk=self.designer_role,
            role="member",
            status="active",
        )
        self.other_designer_membership = Membership.objects.create(
            user=self.other_designer_user,
            organization=self.other_designer_organization,
            role_fk=self.designer_role,
            role="member",
            status="active",
        )

        self.invitation = ProjectDesignerInvitation.objects.create(
            project=self.project,
            membership=self.designer_membership,
            invited_by=self.customer_user,
            inviter_role="customer",
            request_description="Technical design required",
            status="pending",
        )

    def create_attachment(
        self,
        title,
        owner_role,
        uploaded_by,
        file_type="document",
    ):
        return ProjectAttachment.objects.create(
            project=self.project,
            uploaded_by=uploaded_by,
            owner_role=owner_role,
            file="projects/test-{}.txt".format(title.replace(" ", "-")),
            file_type=file_type,
            title=title,
        )

    def accept_invitation(self):
        return accept_designer_invitation(
            self.invitation,
            self.designer_membership,
        )

    def test_legacy_designer_membership_can_access_files_after_acceptance(self):
        self.designer_membership.role_fk = None
        self.designer_membership.role = "designer"
        self.designer_membership.save(update_fields=["role_fk", "role"])

        customer_file = self.create_attachment(
            "Legacy Customer File", "customer", self.customer_user
        )

        self.client.force_authenticate(user=self.designer_user)

        list_response = self.client.get(
            "/api/projects/{}/attachments/".format(self.project.pk)
        )
        self.assertEqual(list_response.status_code, 200)
        self.assertIn(
            customer_file.pk,
            {item["id"] for item in list_response.data},
        )

        pending_upload = SimpleUploadedFile(
            "legacy-pending.pdf",
            b"pending legacy upload",
            content_type="application/pdf",
        )
        pending_response = self.client.post(
            "/api/projects/{}/attachments/".format(self.project.pk),
            {"file": pending_upload, "title": "Legacy Pending Upload"},
            format="multipart",
        )
        self.assertEqual(pending_response.status_code, 403)

        self.accept_invitation()

        accepted_upload = SimpleUploadedFile(
            "legacy-design.pdf",
            b"accepted legacy designer upload",
            content_type="application/pdf",
        )
        accepted_response = self.client.post(
            "/api/projects/{}/attachments/".format(self.project.pk),
            {"file": accepted_upload, "title": "Legacy Designer Output"},
            format="multipart",
        )
        self.assertEqual(accepted_response.status_code, 201)

        own_file = self.create_attachment(
            "Legacy Own Design", "designer", self.designer_user, "design"
        )
        delete_response = self.client.delete(
            "/api/projects/{}/attachments/{}/designer-delete/".format(
                self.project.pk, own_file.pk
            )
        )
        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(
            ProjectAttachment.objects.filter(pk=own_file.pk).exists()
        )

    def test_invited_designer_sees_only_permitted_project_files(self):
        customer_file = self.create_attachment(
            "Customer Technical File", "customer", self.customer_user
        )
        consultant_file = self.create_attachment(
            "Consultant Technical File", "consultant", self.customer_user
        )
        workshop_file = self.create_attachment(
            "Workshop Technical File", "workshop", self.customer_user
        )
        designer_file = self.create_attachment(
            "Another Designer File",
            "designer",
            self.other_designer_user,
            "design",
        )
        company_file = self.create_attachment(
            "Company Private File", "company", self.customer_user
        )

        self.client.force_authenticate(user=self.designer_user)
        response = self.client.get(
            "/api/projects/{}/attachments/".format(self.project.pk)
        )

        self.assertEqual(response.status_code, 200)
        visible_ids = {item["id"] for item in response.data}

        self.assertEqual(
            visible_ids,
            {
                customer_file.pk,
                consultant_file.pk,
                workshop_file.pk,
            },
        )
        self.assertNotIn(designer_file.pk, visible_ids)
        self.assertNotIn(company_file.pk, visible_ids)

    def test_pending_invitation_cannot_upload_or_delete_files(self):
        existing_file = self.create_attachment(
            "Pending Designer File",
            "designer",
            self.designer_user,
            "design",
        )

        self.client.force_authenticate(user=self.designer_user)

        uploaded_file = SimpleUploadedFile(
            "pending-design.pdf",
            b"pending designer upload",
            content_type="application/pdf",
        )
        upload_response = self.client.post(
            "/api/projects/{}/attachments/".format(self.project.pk),
            {
                "file": uploaded_file,
                "title": "Unauthorized Design",
            },
            format="multipart",
        )

        self.assertEqual(upload_response.status_code, 403)
        self.assertFalse(
            ProjectAttachment.objects.filter(
                project=self.project,
                title="Unauthorized Design",
            ).exists()
        )

        delete_response = self.client.delete(
            "/api/projects/{}/attachments/{}/designer-delete/".format(
                self.project.pk,
                existing_file.pk,
            )
        )
        self.assertEqual(delete_response.status_code, 404)
        self.assertTrue(
            ProjectAttachment.objects.filter(pk=existing_file.pk).exists()
        )

    def test_accepted_designer_upload_is_forced_to_designer_design(self):
        self.accept_invitation()
        self.client.force_authenticate(user=self.designer_user)

        uploaded_file = SimpleUploadedFile(
            "design-output.pdf",
            b"accepted designer design",
            content_type="application/pdf",
        )
        response = self.client.post(
            "/api/projects/{}/attachments/".format(self.project.pk),
            {
                "file": uploaded_file,
                "title": "Designer Output",
                "owner_role": "company",
                "file_type": "document",
                "uploaded_by": self.customer_user.pk,
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 201)

        attachment = ProjectAttachment.objects.get(
            project=self.project,
            title="Designer Output",
        )
        self.assertEqual(attachment.uploaded_by, self.designer_user)
        self.assertEqual(attachment.owner_role, "designer")
        self.assertEqual(attachment.file_type, "design")

    def test_accepted_designer_can_delete_only_own_design_file(self):
        self.accept_invitation()

        own_file = self.create_attachment(
            "Own Design File",
            "designer",
            self.designer_user,
            "design",
        )
        other_file = self.create_attachment(
            "Other Designer Design File",
            "designer",
            self.other_designer_user,
            "design",
        )

        self.client.force_authenticate(user=self.designer_user)

        own_response = self.client.delete(
            "/api/projects/{}/attachments/{}/designer-delete/".format(
                self.project.pk,
                own_file.pk,
            )
        )
        self.assertEqual(own_response.status_code, 204)
        self.assertFalse(
            ProjectAttachment.objects.filter(pk=own_file.pk).exists()
        )

        other_response = self.client.delete(
            "/api/projects/{}/attachments/{}/designer-delete/".format(
                self.project.pk,
                other_file.pk,
            )
        )
        self.assertEqual(other_response.status_code, 404)
        self.assertTrue(
            ProjectAttachment.objects.filter(pk=other_file.pk).exists()
        )

    def test_closed_project_blocks_designer_upload_and_delete(self):
        self.accept_invitation()
        existing_file = self.create_attachment(
            "Closed Project Design",
            "designer",
            self.designer_user,
            "design",
        )
        self.project.status = "completed"
        self.project.save(update_fields=["status"])

        self.client.force_authenticate(user=self.designer_user)

        uploaded_file = SimpleUploadedFile(
            "closed-design.pdf",
            b"closed project upload",
            content_type="application/pdf",
        )
        upload_response = self.client.post(
            "/api/projects/{}/attachments/".format(self.project.pk),
            {
                "file": uploaded_file,
                "title": "Closed Project Upload",
            },
            format="multipart",
        )
        self.assertEqual(upload_response.status_code, 404)

        delete_response = self.client.delete(
            "/api/projects/{}/attachments/{}/designer-delete/".format(
                self.project.pk,
                existing_file.pk,
            )
        )
        self.assertEqual(delete_response.status_code, 404)
        self.assertTrue(
            ProjectAttachment.objects.filter(pk=existing_file.pk).exists()
        )


class ProjectActivityTests(TestCase):

    def test_project_activity_can_be_created(self):

        user = User.objects.create_user(
            username="activity_test_user",
            password="testpass123",
        )

        customer = Organization.objects.create(
            name="Activity Customer",
            organization_type="customer",
            owner=user,
        )

        project = Project.objects.create(
            title="Activity Test Project",
            description="Testing activity log",
            customer=customer,
            created_by=user,
            status="draft",
        )

        activity = ProjectActivity.objects.create(
            project=project,
            event_type="project.created",
            metadata={
                "source": "test"
            },
        )

        self.assertEqual(
            activity.project,
            project,
        )

        self.assertEqual(
            activity.event_type,
            "project.created",
        )

        self.assertEqual(
            activity.metadata["source"],
            "test",
        )

class ProjectActivityServiceTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="audit_actor",
            email="audit_actor@example.test",
            password="testpass123",
        )

        self.other_user = User.objects.create_user(
            username="audit_other",
            email="audit_other@example.test",
            password="testpass123",
        )

        self.organization = Organization.objects.create(
            name="Audit Organization",
            organization_type="company",
            status="active",
            owner=self.user,
        )

        self.role = OrganizationRole.objects.create(
            name="audit_consultant",
            organization_type="company",
        )

        self.membership = Membership.objects.create(
            user=self.user,
            organization=self.organization,
            role_fk=self.role,
            role="member",
            status="active",
        )

        self.project = Project.objects.create(
            title="Audit Service Project",
            description="Testing central activity service",
            customer=self.organization,
            created_by=self.user,
            status="draft",
        )

    def test_activity_records_explicit_actor_membership_context(self):
        activity = create_project_activity(
            project=self.project,
            event_type="project.created",
            actor=self.user,
            membership=self.membership,
            metadata={"source": "test"},
        )

        self.assertEqual(activity.actor, self.user)
        self.assertEqual(activity.metadata["source"], "test")
        self.assertEqual(
            activity.metadata["actor_context"],
            {
                "membership_id": self.membership.pk,
                "role": "audit_consultant",
                "membership_status": "active",
                "organization_id": self.organization.pk,
                "organization_name": "Audit Organization",
                "organization_type": "company",
            },
        )

    def test_activity_can_use_legacy_membership_role(self):
        self.membership.role_fk = None
        self.membership.role = "manager"
        self.membership.save(update_fields=["role_fk", "role"])

        activity = create_project_activity(
            project=self.project,
            event_type="project.created",
            membership=self.membership,
        )

        self.assertEqual(activity.actor, self.user)
        self.assertEqual(
            activity.metadata["actor_context"]["role"],
            "manager",
        )

    def test_activity_rejects_membership_of_another_actor(self):
        with self.assertRaises(ValueError):
            create_project_activity(
                project=self.project,
                event_type="project.created",
                actor=self.other_user,
                membership=self.membership,
            )

        self.assertEqual(
            ProjectActivity.objects.filter(
                project=self.project
            ).count(),
            0,
        )

    def test_activity_rejects_non_dictionary_metadata(self):
        with self.assertRaises(TypeError):
            create_project_activity(
                project=self.project,
                event_type="project.created",
                actor=self.user,
                metadata=["invalid"],
            )

        self.assertEqual(
            ProjectActivity.objects.filter(
                project=self.project
            ).count(),
            0,
        )


    def test_send_project_to_consultant_records_actor_membership_context(self):
        send_project_to_consultant(
            self.project,
            actor=self.user,
            membership=self.membership,
        )

        activity = ProjectActivity.objects.get(
            project=self.project,
            event_type="project.sent_to_consultant",
        )

        self.assertEqual(activity.actor, self.user)
        self.assertEqual(
            activity.metadata["actor_context"]["membership_id"],
            self.membership.pk,
        )
        self.assertEqual(
            activity.metadata["actor_context"]["organization_id"],
            self.organization.pk,
        )
        self.assertEqual(self.project.status, "consulting")

    def test_claim_project_records_consultant_membership_context(self):
        consultant_role = OrganizationRole.objects.create(
            name="consultant",
            organization_type="company",
        )
        consultant_membership = Membership.objects.create(
            user=self.other_user,
            organization=self.organization,
            role_fk=consultant_role,
            role="consultant",
            status="active",
        )

        self.project.status = "consulting"
        self.project.save(update_fields=["status"])

        claim_project(
            project=self.project,
            membership=consultant_membership,
        )

        activity = ProjectActivity.objects.get(
            project=self.project,
            event_type="project.consultant_claimed",
        )

        self.assertEqual(activity.actor, self.other_user)
        self.assertEqual(
            activity.metadata["actor_context"]["membership_id"],
            consultant_membership.pk,
        )
        self.assertEqual(
            activity.metadata["actor_context"]["role"],
            "consultant",
        )
        self.assertEqual(
            activity.metadata["actor_context"]["organization_id"],
            self.organization.pk,
        )


class ProjectActivityAPITests(TestCase):

    def setUp(self):
        self.client = APIClient()

        self.user = User.objects.create_user(
            username="activity_customer",
            email="activity_customer@example.com",
            password="testpass123",
        )

        self.other_user = User.objects.create_user(
            username="activity_other",
            email="other_activity@example.com",
            password="testpass123",
        )

        self.customer = Organization.objects.create(
            name="Activity Customer",
            organization_type="customer",
            status="active",
            owner=self.user,
        )

        self.customer_role = OrganizationRole.objects.create(
            name="activity_owner",
            organization_type="customer",
        )

        self.customer_membership = Membership.objects.create(
            user=self.user,
            organization=self.customer,
            role_fk=self.customer_role,
            status="active",
        )

        self.project = Project.objects.create(
            title="Activity Project",
            description="Activity Test",
            customer=self.customer,
            created_by=self.user,
            status="draft",
        )

        ProjectActivity.objects.create(
            project=self.project,
            actor=self.user,
            event_type="project.created",
            metadata={
                "source": "test",
                "attachment_id": 987,
                "user_id": self.user.pk,
                "internal_note": "private customer information",
                "actor_context": {
                    "membership_id": self.customer_membership.pk,
                    "role": "customer",
                    "organization_id": self.customer.pk,
                    "organization_name": self.customer.name,
                    "organization_type": "customer",
                },
            },
        )

    def test_customer_can_view_project_activity_with_sanitized_metadata(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.get(
            "/api/projects/{}/activity/".format(self.project.id)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

        activity = response.data[0]

        self.assertEqual(activity["event_type"], "project.created")
        self.assertEqual(activity["metadata"], {"source": "test"})
        self.assertIsNone(activity["actor_username"])

        self.assertNotIn("attachment_id", activity["metadata"])
        self.assertNotIn("user_id", activity["metadata"])
        self.assertNotIn("internal_note", activity["metadata"])
        self.assertNotIn("actor_context", activity["metadata"])

    def test_active_consultant_assignment_can_view_full_project_activity(self):
        from .models import ProjectAssignment

        consultant_role, _ = OrganizationRole.objects.get_or_create(
            name="consultant",
            organization_type="company",
        )

        consultant_org = Organization.objects.create(
            name="Activity Consultant Organization",
            organization_type="company",
            status="active",
            owner=self.other_user,
        )

        consultant_membership = Membership.objects.create(
            user=self.other_user,
            organization=consultant_org,
            role_fk=consultant_role,
            status="active",
        )

        ProjectAssignment.objects.create(
            project=self.project,
            membership=consultant_membership,
            assigned_by=self.user,
            status="active",
        )

        self.client.force_authenticate(user=self.other_user)

        response = self.client.get(
            "/api/projects/{}/activity/".format(self.project.id)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

        activity = response.data[0]

        self.assertEqual(activity["event_type"], "project.created")
        self.assertEqual(
            activity["actor_username"],
            "activity_customer",
        )

        self.assertEqual(
            activity["metadata"]["attachment_id"],
            987,
        )
        self.assertEqual(
            activity["metadata"]["user_id"],
            self.user.pk,
        )
        self.assertEqual(
            activity["metadata"]["internal_note"],
            "private customer information",
        )
        self.assertEqual(
            activity["metadata"]["actor_context"]["organization_id"],
            self.customer.pk,
        )

    def test_accepted_workshop_sees_only_its_own_activity(self):
        workshop_role, _ = OrganizationRole.objects.get_or_create(
            name="workshop",
            organization_type="workshop",
        )

        workshop = Organization.objects.create(
            name="Activity Workshop",
            organization_type="workshop",
            status="active",
            owner=self.other_user,
        )

        Membership.objects.create(
            user=self.other_user,
            organization=workshop,
            role_fk=workshop_role,
            status="active",
        )

        competitor_user = User.objects.create_user(
            username="activity_competitor",
            email="activity_competitor@example.com",
            password="testpass123",
        )

        competitor = Organization.objects.create(
            name="Activity Competitor Workshop",
            organization_type="workshop",
            status="active",
            owner=competitor_user,
        )

        tender = Tender.objects.create(
            project=self.project,
            title="Activity Workshop Tender",
        )

        TenderParticipant.objects.create(
            tender=tender,
            organization=workshop,
            response_status="accepted",
        )

        TenderParticipant.objects.create(
            tender=tender,
            organization=competitor,
            response_status="accepted",
        )

        ProjectActivity.objects.create(
            project=self.project,
            actor=self.other_user,
            event_type="project.attachment_uploaded",
            metadata={
                "source": "workshop",
                "title": "Workshop attachment",
                "file_type": "pdf",
                "owner_role": "workshop",
                "attachment_id": 111,
                "user_id": self.other_user.pk,
                "actor_context": {
                    "membership_id": 456,
                    "role": "workshop",
                    "organization_id": workshop.pk,
                    "organization_name": workshop.name,
                    "organization_type": "workshop",
                },
            },
        )

        ProjectActivity.objects.create(
            project=self.project,
            actor=competitor_user,
            event_type="project.attachment_uploaded",
            metadata={
                "source": "competitor",
                "title": "Competitor private attachment",
                "file_type": "pdf",
                "owner_role": "workshop",
                "attachment_id": 222,
                "user_id": competitor_user.pk,
                "actor_context": {
                    "membership_id": 789,
                    "role": "workshop",
                    "organization_id": competitor.pk,
                    "organization_name": competitor.name,
                    "organization_type": "workshop",
                },
            },
        )

        self.client.force_authenticate(user=self.other_user)

        response = self.client.get(
            "/api/projects/{}/activity/".format(self.project.id)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

        activity = response.data[0]

        self.assertEqual(
            activity["event_type"],
            "project.attachment_uploaded",
        )

        self.assertEqual(
            activity["metadata"],
            {
                "source": "workshop",
                "title": "Workshop attachment",
                "file_type": "pdf",
                "owner_role": "workshop",
            },
        )

        self.assertIsNone(activity["actor_username"])

        self.assertNotIn("attachment_id", activity["metadata"])
        self.assertNotIn("user_id", activity["metadata"])
        self.assertNotIn("actor_context", activity["metadata"])

        self.assertNotEqual(
            activity["metadata"].get("title"),
            "Competitor private attachment",
        )

    def test_customer_cannot_see_workshop_attachment_details(self):
        ProjectActivity.objects.create(
            project=self.project,
            actor=self.other_user,
            event_type="project.attachment_uploaded",
            metadata={
                "source": "workshop",
                "title": "Private Workshop Drawing",
                "file_type": "dwg",
                "owner_role": "workshop",
                "attachment_id": 456,
                "user_id": self.other_user.pk,
                "actor_context": {
                    "organization_id": 999,
                    "organization_name": "Private Workshop",
                },
            },
        )

        self.client.force_authenticate(user=self.user)

        response = self.client.get(
            "/api/projects/{}/activity/".format(self.project.id)
        )

        self.assertEqual(response.status_code, 200)

        attachment_activity = next(
            item for item in response.data
            if item["event_type"] == "project.attachment_uploaded"
        )

        self.assertEqual(
            attachment_activity["metadata"],
            {"source": "workshop"},
        )
        self.assertIsNone(attachment_activity["actor_username"])

    def test_accepted_workshop_sees_sanitized_workflow_events(self):
        workshop_role, _ = OrganizationRole.objects.get_or_create(
            name="workshop",
            organization_type="workshop",
        )

        workshop = Organization.objects.create(
            name="Workflow Activity Workshop",
            organization_type="workshop",
            status="active",
            owner=self.other_user,
        )

        Membership.objects.create(
            user=self.other_user,
            organization=workshop,
            role_fk=workshop_role,
            status="active",
        )

        tender = Tender.objects.create(
            project=self.project,
            title="Workflow Activity Tender",
        )

        TenderParticipant.objects.create(
            tender=tender,
            organization=workshop,
            response_status="accepted",
        )

        workflow_events = (
            "project.sent_to_consultant",
            "project.consultant_claimed",
            "project.consultant_reassigned",
        )

        for event_type in workflow_events:
            ProjectActivity.objects.create(
                project=self.project,
                actor=self.other_user,
                event_type=event_type,
                metadata={
                    "operations_user_id": self.other_user.pk,
                    "previous_assignment": {
                        "user_id": self.user.pk,
                        "organization_id": self.customer.pk,
                    },
                    "new_assignment": {
                        "user_id": self.other_user.pk,
                        "organization_id": workshop.pk,
                    },
                },
            )

        self.client.force_authenticate(user=self.other_user)

        response = self.client.get(
            "/api/projects/{}/activity/".format(self.project.id)
        )

        self.assertEqual(response.status_code, 200)

        returned_events = {
            item["event_type"]: item
            for item in response.data
        }

        for event_type in workflow_events:
            self.assertIn(event_type, returned_events)
            self.assertEqual(
                returned_events[event_type]["metadata"],
                {},
            )
            self.assertIsNone(
                returned_events[event_type]["actor_username"]
            )

    def test_pending_workshop_participant_cannot_view_project_activity(self):
        workshop_role, _ = OrganizationRole.objects.get_or_create(
            name="workshop",
            organization_type="workshop",
        )

        workshop = Organization.objects.create(
            name="Pending Activity Workshop",
            organization_type="workshop",
            status="active",
            owner=self.other_user,
        )

        Membership.objects.create(
            user=self.other_user,
            organization=workshop,
            role_fk=workshop_role,
            status="active",
        )

        tender = Tender.objects.create(
            project=self.project,
            title="Pending Activity Tender",
        )

        TenderParticipant.objects.create(
            tender=tender,
            organization=workshop,
            response_status="pending",
        )

        self.client.force_authenticate(user=self.other_user)

        response = self.client.get(
            "/api/projects/{}/activity/".format(self.project.id)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_other_user_cannot_view_project_activity(self):
        self.client.force_authenticate(user=self.other_user)

        response = self.client.get(
            "/api/projects/{}/activity/".format(self.project.id)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)


class ProjectTenderVisibilityTests(TestCase):

    def setUp(self):
        from django.utils import timezone
        from organizations.models import (
            Membership,
            Organization,
            OrganizationRole,
        )
        from projects.models import ProjectAssignment
        from tenders.models import Tender, TenderRound, Bid

        self.customer_user = User.objects.create_user(
            username="tender_visibility_customer",
            email="tender_visibility_customer@example.com",
            password="test-password",
        )

        self.consultant_user = User.objects.create_user(
            username="tender_visibility_consultant",
            email="tender_visibility_consultant@example.com",
            password="test-password",
        )

        customer_role, _ = OrganizationRole.objects.get_or_create(
            name="owner",
            organization_type="customer",
        )

        consultant_role, _ = OrganizationRole.objects.get_or_create(
            name="consultant",
            organization_type="company",
        )

        self.customer_org = Organization.objects.create(
            name="Tender Visibility Customer",
            organization_type="customer",
            status="active",
            owner=self.customer_user,
        )

        self.consultant_org = Organization.objects.create(
            name="Tender Visibility Consultant",
            organization_type="company",
            status="active",
            owner=self.consultant_user,
        )

        Membership.objects.create(
            user=self.customer_user,
            organization=self.customer_org,
            role_fk=customer_role,
            status="active",
        )

        consultant_membership = Membership.objects.create(
            user=self.consultant_user,
            organization=self.consultant_org,
            role_fk=consultant_role,
            status="active",
        )

        self.project = Project.objects.create(
            title="Tender Visibility Test Project",
            description="Project for tender visibility tests",
            customer=self.customer_org,
            created_by=self.customer_user,
            status="tender",
        )

        ProjectItem.objects.create(
            project=self.project,
            name="Tender Visibility Test Item",
            description="Item for tender visibility tests",
            quantity=1,
        )

        ProjectAssignment.objects.create(
            project=self.project,
            membership=consultant_membership,
            assigned_by=self.customer_user,
            status="active",
        )

        self.tender = Tender.objects.create(
            project=self.project,
            title="Tender Visibility Test",
            status="closed",
        )

        self.round = TenderRound.objects.create(
            tender=self.tender,
            round_number=1,
            status="evaluated",
            closed_at=timezone.now(),
        )

        from tenders.alias_generator import assign_bid_alias

        self.bids = []

        for index, amount in enumerate(
            [1000, 2000, 3000, 4000],
            start=1,
        ):
            workshop_owner = User.objects.create_user(
                username=f"visibility_workshop_owner_{index}",
                email=f"visibility_workshop_owner_{index}@example.com",
                password="test-password",
            )
            workshop = Organization.objects.create(
                name=f"Visibility Workshop {index}",
                organization_type="workshop",
                status="active",
                owner=workshop_owner,
            )

            bid = Bid.objects.create(
                tender_round=self.round,
                workshop=workshop,
                total_amount=amount,
                final_amount=amount,
                discount_percentage=0,
                discount_amount=0,
                production_days=index * 5,
                delivery_days=index * 2,
                warranty_months=12 + index,
                technical_notes="test bid",
                status="submitted",
            )

            assign_bid_alias(bid)
            self.bids.append(bid)

        self.url = f"/api/projects/{self.project.id}/tender/"

        self.customer_client = APIClient()
        self.customer_client.force_authenticate(
            user=self.customer_user,
        )

        self.consultant_client = APIClient()
        self.consultant_client.force_authenticate(
            user=self.consultant_user,
        )

    def assert_no_price_fields(self, value):
        sensitive_fields = {
            "total_amount",
            "discount_percentage",
            "discount_amount",
            "final_amount",
            "unit_price",
            "total_price",
        }

        if isinstance(value, dict):
            self.assertTrue(
                sensitive_fields.isdisjoint(value.keys()),
                msg=(
                    "Sensitive price fields found in response: "
                    f"{sensitive_fields.intersection(value.keys())}"
                ),
            )

            for nested_value in value.values():
                self.assert_no_price_fields(nested_value)

        elif isinstance(value, list):
            for nested_value in value:
                self.assert_no_price_fields(nested_value)

    def test_customer_cannot_see_bids_or_prices_before_reveal(self):
        self.tender.revealed_at = None
        self.tender.reveal_at = None
        self.tender.save(
            update_fields=["revealed_at", "reveal_at"],
        )

        response = self.customer_client.get(self.url)

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertIsNone(data["evaluation"])

        tender_data = data["tender"]
        self.assertIsNotNone(tender_data)

        nested_bids = [
            bid
            for round_data in tender_data["rounds"]
            for bid in round_data["bids"]
        ]

        self.assertEqual(len(nested_bids), len(self.bids))

        for bid in nested_bids:
            self.assertTrue(bid["public_alias"])
            self.assertNotIn("id", bid)
            self.assertNotIn("workshop", bid)
            self.assertNotIn("workshop_name", bid)

        self.assert_no_price_fields(data)
        self.assert_no_price_fields(data)

    def test_customer_sees_prices_after_preliminary_approval_without_workshop_identity(self):
        from django.utils import timezone

        self.tender.preliminary_approved_at = timezone.now()
        self.tender.revealed_at = None
        self.tender.commission_check_1 = False
        self.tender.commission_check_2 = False
        self.tender.rankings_published_at = None
        self.tender.save(update_fields=[
            "preliminary_approved_at",
            "revealed_at",
            "commission_check_1",
            "commission_check_2",
            "rankings_published_at",
        ])

        response = self.customer_client.get(self.url)

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsNone(data["evaluation"])

        nested_bids = [
            bid
            for round_data in data["tender"]["rounds"]
            for bid in round_data["bids"]
        ]
        self.assertEqual(len(nested_bids), len(self.bids))

        for bid in nested_bids:
            self.assertIn("total_amount", bid)
            self.assertIn("final_amount", bid)
            self.assertIn("discount_amount", bid)
            self.assertTrue(bid["public_alias"])
            self.assertNotIn("workshop", bid)
            self.assertNotIn("workshop_name", bid)
            self.assertNotIn("workshop_id", bid)

    def test_customer_only_sees_top_three_workshop_identities_after_rankings_published(self):
        from django.utils import timezone

        now = timezone.now()
        self.tender.revealed_at = now
        self.tender.commission_check_1 = True
        self.tender.commission_check_2 = True
        self.tender.rankings_published_at = now
        self.tender.save(update_fields=[
            "revealed_at",
            "commission_check_1",
            "commission_check_2",
            "rankings_published_at",
        ])

        response = self.customer_client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.data["evaluation"])

        results = response.data["evaluation"]["results"]
        self.assertEqual(len(results), len(self.bids))

        for result in results:
            if result["rank"] <= 3:
                self.assertIsNotNone(result["workshop_name"])
                self.assertIsNotNone(result["workshop_id"])
            else:
                self.assertIsNone(result["workshop_name"])
                self.assertIsNone(result["workshop_id"])

        self.assertEqual(
            response.data["evaluation"]["summary"]["winner"],
            next(
                result["workshop_name"]
                for result in results
                if result["rank"] == 1
            ),
        )

    def test_customer_sees_all_bids_after_reveal(self):
        from django.utils import timezone

        now = timezone.now()
        self.tender.revealed_at = now
        self.tender.commission_check_1 = True
        self.tender.commission_check_2 = True
        self.tender.rankings_published_at = now
        self.tender.save(update_fields=[
            "revealed_at",
            "commission_check_1",
            "commission_check_2",
            "rankings_published_at",
        ])

        response = self.customer_client.get(self.url)

        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertIsNotNone(data["evaluation"])

        results = data["evaluation"]["results"]
        self.assertEqual(len(results), len(self.bids))

        visible_bid_ids = {
            result["bid_id"]
            for result in results
            if result.get("bid_id") is not None
        }

        nested_bids = [
            bid
            for round_data in data["tender"]["rounds"]
            for bid in round_data["bids"]
        ]

        self.assertEqual(len(nested_bids), len(self.bids))

        expected_aliases = set(
            Bid.objects.filter(
                id__in=visible_bid_ids,
            ).values_list("public_alias", flat=True)
        )

        nested_aliases = {
            bid["public_alias"]
            for bid in nested_bids
        }

        self.assertEqual(nested_aliases, expected_aliases)

        for bid in nested_bids:
            self.assertNotIn("id", bid)
            self.assertNotIn("workshop", bid)

            self.assertIn("total_amount", bid)
            self.assertIn("final_amount", bid)
            self.assertIn("discount_amount", bid)

            if bid["rank"] in (1, 2, 3):
                self.assertTrue(bid["workshop_name"])
            else:
                self.assertIsNone(bid["workshop_name"])

    def test_authorized_consultant_can_see_all_bids_after_reveal(self):
        from django.utils import timezone

        self.tender.revealed_at = timezone.now()
        self.tender.save(update_fields=["revealed_at"])

        response = self.consultant_client.get(self.url)

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertIsNotNone(data["evaluation"])

        nested_bids = [
            bid
            for round_data in data["tender"]["rounds"]
            for bid in round_data["bids"]
        ]

        self.assertEqual(len(nested_bids), len(self.bids))

        returned_bid_ids = {
            bid["id"]
            for bid in nested_bids
        }

        expected_bid_ids = {
            bid.id
            for bid in self.bids
        }

        self.assertEqual(returned_bid_ids, expected_bid_ids)


    def test_authorized_consultant_sees_anonymous_bids_before_reveal(self):

        self.tender.revealed_at = None
        self.tender.reveal_at = None

        self.tender.save(
            update_fields=[
                "revealed_at",
                "reveal_at",
            ],
        )

        response = self.consultant_client.get(
            self.url
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        data = response.json()

        self.assertIsNone(
            data["evaluation"]
        )

        nested_bids = [
            bid
            for round_data in data["tender"]["rounds"]
            for bid in round_data["bids"]
        ]

        self.assertEqual(
            len(nested_bids),
            len(self.bids),
        )

        for bid in nested_bids:

            self.assertTrue(
                bid["public_alias"]
            )

            self.assertNotIn(
                "workshop",
                bid,
            )

            self.assertNotIn(
                "workshop_name",
                bid,
            )

        self.assert_no_price_fields(data)
class ProjectTenderVisibilityAPITests(TestCase):

    def setUp(self):

        self.client = APIClient()

        self.user = User.objects.create_user(
            username="tender_visibility_api_user",
            password="testpass123",
        )

        self.customer = Organization.objects.create(
            name="API Customer",
            organization_type="customer",
            status="active",
            owner=self.user,
        )

        role = OrganizationRole.objects.create(
            name="owner",
            organization_type="customer",
        )

        Membership.objects.create(
            user=self.user,
            organization=self.customer,
            role_fk=role,
            status="active",
        )

        self.client.force_authenticate(
            user=self.user
        )

        self.project = Project.objects.create(
            title="Visibility API Project",
            customer=self.customer,
            created_by=self.user,
            status="tender",
        )

        ProjectItem.objects.create(
            project=self.project,
            name="Visibility Test Item",
        )

        self.tender = Tender.objects.create(
            project=self.project,
            title="Visibility API Tender",
            status="open",
            reveal_at=timezone.now() + timezone.timedelta(hours=2),
        )

        self.round = TenderRound.objects.create(
            tender=self.tender,
            round_number=1,
            status="closed",
        )

        self.workshop = Organization.objects.create(
            name="Hidden Workshop",
            organization_type="workshop",
            owner=self.user,
        )

        self.bid = Bid.objects.create(
            tender_round=self.round,
            workshop=self.workshop,
            total_amount=5000000,
            status="submitted",
            public_alias="ALPHA-4A12",
        )


    def test_pre_reveal_tender_does_not_expose_price_in_api(self):

        response = self.client.get(
            "/api/projects/{}/tender/".format(
                self.project.id
            )
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        data = response.json()

        bids = (
            data["tender"]["rounds"][0]["bids"]
        )

        self.assertEqual(
            len(bids),
            1,
        )

        bid = bids[0]

        self.assertIn(
            "public_alias",
            bid,
        )

        self.assertNotIn(
            "total_amount",
            bid,
        )

        self.assertNotIn(
            "final_amount",
            bid,
        )

        self.assertEqual(
            bid["public_alias"],
            "ALPHA-4A12",
        )

        self.assertNotIn(
            "workshop",
            bid,
        )

        self.assertNotIn(
            "workshop_name",
            bid,
        )

        self.assertFalse(
            data["visibility"]["show_workshop_identity"]
        )

        self.assertFalse(
            data["visibility"]["show_price"]
        )

    def test_workshop_sees_only_its_own_bid_before_and_after_reveal(self):
        workshop_user = User.objects.create_user(
            username="visibility_workshop_user",
            email="visibility_workshop_user@example.com",
            password="testpass123",
        )

        workshop_role = OrganizationRole.objects.create(
            name="workshop_member_visibility_test",
            organization_type="workshop",
        )

        Membership.objects.create(
            user=workshop_user,
            organization=self.workshop,
            role_fk=workshop_role,
            status="active",
        )

        rival_workshop = Organization.objects.create(
            name="Rival Workshop",
            organization_type="workshop",
            owner=self.user,
        )

        TenderParticipant.objects.create(
            tender=self.tender,
            organization=self.workshop,
        )
        TenderParticipant.objects.create(
            tender=self.tender,
            organization=rival_workshop,
        )

        Bid.objects.create(
            tender_round=self.round,
            workshop=rival_workshop,
            total_amount=9000000,
            status="submitted",
            public_alias="BRAVO-9B21",
        )

        client = APIClient()
        client.force_authenticate(user=workshop_user)
        url = "/api/projects/{}/tender/".format(self.project.id)

        for reveal in (False, True):
            if reveal:
                self.tender.revealed_at = timezone.now()
                self.tender.save(update_fields=["revealed_at"])

            response = client.get(url)
            self.assertEqual(response.status_code, 200)

            data = response.json()
            bids = data["tender"]["rounds"][0]["bids"]

            self.assertEqual(len(bids), 1)
            self.assertEqual(bids[0]["workshop"], self.workshop.id)


class CustomerStandardizationAPITests(TestCase):

    def setUp(self):
        self.client = APIClient()

        self.user = User.objects.create_user(
            username="standardization_customer",
            email="standardization_customer@example.com",
            password="testpass123",
        )

        self.other_user = User.objects.create_user(
            username="standardization_other",
            email="standardization_other@example.com",
            password="testpass123",
        )

        self.customer = Organization.objects.create(
            name="Standardization Customer",
            organization_type="customer",
            status="active",
            owner=self.user,
        )

        role = OrganizationRole.objects.create(
            name="owner",
            organization_type="customer",
        )

        Membership.objects.create(
            user=self.user,
            organization=self.customer,
            role_fk=role,
            status="active",
        )

        self.project = Project.objects.create(
            title="Standardization API Project",
            customer=self.customer,
            created_by=self.user,
            status="consulting",
        )

    def test_customer_can_view_own_project_standardization(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.get(
            f"/api/projects/{self.project.id}/standardization/view/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["project_id"],
            self.project.id,
        )
        self.assertEqual(response.data["items"], [])

    def test_other_user_cannot_view_customer_standardization(self):
        self.client.force_authenticate(user=self.other_user)

        response = self.client.get(
            f"/api/projects/{self.project.id}/standardization/view/"
        )

        self.assertEqual(response.status_code, 404)

class ProjectDesignerInvitationServiceTests(TestCase):

    def setUp(self):
        self.customer_user = User.objects.create_user(
            username="designer_test_customer",
            email="designer_customer@example.test",
            password="testpass123",
        )

        self.designer_user = User.objects.create_user(
            username="designer_test_user",
            email="designer_user@example.test",
            password="testpass123",
        )

        self.other_designer_user = User.objects.create_user(
            username="designer_test_other",
            email="designer_other@example.test",
            password="testpass123",
        )

        self.customer = Organization.objects.create(
            name="Designer Test Customer",
            organization_type="customer",
            status="active",
            owner=self.customer_user,
        )

        self.project = Project.objects.create(
            title="Designer Invitation Test Project",
            description="Project for designer invitation service tests",
            customer=self.customer,
            created_by=self.customer_user,
            status="draft",
        )

        self.designer_role = OrganizationRole.objects.create(
            name="designer",
            organization_type="designer",
        )

        self.designer_organization = Organization.objects.create(
            name="Designer Test Studio",
            organization_type="designer",
            status="active",
            owner=self.designer_user,
        )

        self.other_designer_organization = Organization.objects.create(
            name="Other Designer Studio",
            organization_type="designer",
            status="active",
            owner=self.other_designer_user,
        )

        self.designer_membership = Membership.objects.create(
            user=self.designer_user,
            organization=self.designer_organization,
            role_fk=self.designer_role,
            role="member",
            status="active",
        )

        self.other_designer_membership = Membership.objects.create(
            user=self.other_designer_user,
            organization=self.other_designer_organization,
            role_fk=self.designer_role,
            role="member",
            status="active",
        )

    def create_invitation(self, membership=None, **kwargs):
        defaults = {
            "project": self.project,
            "membership": membership or self.designer_membership,
            "invited_by": self.customer_user,
            "inviter_role": "customer",
            "request_description": "Technical design required",
            "status": "pending",
        }
        defaults.update(kwargs)
        return ProjectDesignerInvitation.objects.create(**defaults)

    def test_viewing_invitation_does_not_create_participation(self):
        invitation = self.create_invitation()

        result = view_designer_invitation(
            invitation,
            self.designer_membership,
        )

        invitation.refresh_from_db()

        self.assertEqual(result["status"], "viewed")
        self.assertEqual(invitation.status, "viewed")
        self.assertIsNotNone(invitation.viewed_at)

        self.assertFalse(
            ProjectDesignerParticipation.objects.filter(
                project=self.project,
                membership=self.designer_membership,
                status="active",
            ).exists()
        )

        self.assertTrue(
            ProjectActivity.objects.filter(
                project=self.project,
                event_type="project.designer_invitation_viewed",
            ).exists()
        )

    @patch("chat.services.refresh_project_chat_access")
    def test_acceptance_refreshes_project_chat_access_after_commit(self, refresh_chat):
        invitation = self.create_invitation()

        with self.captureOnCommitCallbacks(execute=True):
            result = accept_designer_invitation(
                invitation,
                self.designer_membership,
            )

        self.assertEqual(result["status"], "accepted")
        refresh_chat.assert_called_once_with(
            self.project.pk,
            added_by=self.designer_user,
        )

    def test_acceptance_creates_lead_and_closes_competing_invitations(self):
        invitation = self.create_invitation()

        competing_invitation = self.create_invitation(
            membership=self.other_designer_membership,
        )

        result = accept_designer_invitation(
            invitation,
            self.designer_membership,
        )

        invitation.refresh_from_db()
        competing_invitation.refresh_from_db()

        self.assertEqual(result["status"], "accepted")
        self.assertEqual(invitation.status, "accepted")
        self.assertEqual(competing_invitation.status, "closed")

        participation = ProjectDesignerParticipation.objects.get(
            project=self.project,
            membership=self.designer_membership,
            status="active",
        )

        self.assertEqual(participation.participation_role, "lead")
        self.assertEqual(participation.invitation_id, invitation.pk)

        self.assertEqual(
            ProjectDesignerParticipation.objects.filter(
                project=self.project,
                status="active",
                participation_role="lead",
            ).count(),
            1,
        )

        self.assertTrue(
            ProjectActivity.objects.filter(
                project=self.project,
                event_type="project.designer_invitation_accepted",
            ).exists()
        )

        self.assertTrue(
            ProjectActivity.objects.filter(
                project=self.project,
                event_type="project.designer_invitation_closed",
                metadata__invitation_id=competing_invitation.pk,
            ).exists()
        )

    def test_rejection_records_event_without_participation(self):
        invitation = self.create_invitation()

        result = reject_designer_invitation(
            invitation,
            self.designer_membership,
        )

        invitation.refresh_from_db()

        self.assertEqual(result["status"], "rejected")
        self.assertEqual(invitation.status, "rejected")
        self.assertIsNotNone(invitation.responded_at)

        self.assertFalse(
            ProjectDesignerParticipation.objects.filter(
                project=self.project,
                membership=self.designer_membership,
            ).exists()
        )

        self.assertTrue(
            ProjectActivity.objects.filter(
                project=self.project,
                event_type="project.designer_invitation_rejected",
            ).exists()
        )

    def test_expired_invitation_cannot_be_accepted(self):
        invitation = self.create_invitation(
            response_deadline=timezone.now() - timedelta(minutes=1),
        )

        result = accept_designer_invitation(
            invitation,
            self.designer_membership,
        )

        invitation.refresh_from_db()

        self.assertEqual(result["status"], "expired")
        self.assertEqual(invitation.status, "expired")
        self.assertIsNotNone(invitation.responded_at)

        self.assertFalse(
            ProjectDesignerParticipation.objects.filter(
                project=self.project,
                membership=self.designer_membership,
            ).exists()
        )

        self.assertTrue(
            ProjectActivity.objects.filter(
                project=self.project,
                event_type="project.designer_invitation_expired",
            ).exists()
        )

    def test_designer_cannot_respond_to_another_members_invitation(self):
        invitation = self.create_invitation()

        with self.assertRaises(ValueError):
            accept_designer_invitation(
                invitation,
                self.other_designer_membership,
            )

        invitation.refresh_from_db()
        self.assertEqual(invitation.status, "pending")

        self.assertFalse(
            ProjectDesignerParticipation.objects.filter(
                project=self.project,
            ).exists()
        )

    def test_membership_without_designer_role_is_rejected(self):
        invalid_role = OrganizationRole.objects.create(
            name="member",
            organization_type="designer",
        )

        invalid_membership = Membership.objects.create(
            user=self.other_designer_user,
            organization=self.other_designer_organization,
            role_fk=invalid_role,
            role="member",
            status="active",
        )

        invitation = self.create_invitation()

        with self.assertRaises(ValueError):
            view_designer_invitation(
                invitation,
                invalid_membership,
            )

        invitation.refresh_from_db()
        self.assertEqual(invitation.status, "pending")

    def test_second_acceptance_cannot_take_closed_invitation(self):
        first_invitation = self.create_invitation()

        second_invitation = self.create_invitation(
            membership=self.other_designer_membership,
        )

        accept_designer_invitation(
            first_invitation,
            self.designer_membership,
        )

        result = accept_designer_invitation(
            second_invitation,
            self.other_designer_membership,
        )

        second_invitation.refresh_from_db()

        self.assertEqual(result["status"], "closed")
        self.assertEqual(second_invitation.status, "closed")

        self.assertFalse(
            ProjectDesignerParticipation.objects.filter(
                project=self.project,
                membership=self.other_designer_membership,
                status="active",
            ).exists()
        )
