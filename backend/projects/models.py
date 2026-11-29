from django.db import models
from django.conf import settings
from django.utils import timezone
from organizations.models import Organization


class Project(models.Model):

    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('consulting', 'Consulting'),
        ('tender', 'Tender'),
        ('production', 'Production'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    title = models.CharField(
        max_length=255
    )

    description = models.TextField(
        blank=True
    )
    estimated_budget = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True
    )

    required_delivery_days = models.PositiveIntegerField(
        null=True,
        blank=True
    )

    location = models.CharField(
        max_length=255,
        blank=True
    )

    customer = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='customer_projects'
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_projects'
    )

    status = models.CharField(
        max_length=50,
        choices=STATUS_CHOICES,
        default='draft'
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    def __str__(self):
        return self.title

class ProjectAttachment(models.Model):

    TYPE_CHOICES = [
        ('image', 'Image'),
        ('document', 'Document'),
        ('design', 'Design'),
        ('other', 'Other'),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='attachments'
    )

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    OWNER_ROLE_CHOICES = [
        ("customer","Customer"),
        ("consultant","Consultant"),
        ("workshop","Workshop"),
        ("designer","Designer"),
        ("company","Company"),
    ]

    owner_role = models.CharField(
        max_length=30,
        choices=OWNER_ROLE_CHOICES,
        default="customer"
    )

    file = models.FileField(
        upload_to='projects/%Y/%m/'
    )

    file_type = models.CharField(
        max_length=30,
        choices=TYPE_CHOICES,
        default='other'
    )

    title = models.CharField(
        max_length=255,
        blank=True
    )

    description = models.TextField(
        blank=True
    )

    version = models.PositiveIntegerField(
        default=1
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )


    def __str__(self):
        return self.title or self.file.name

class ProjectItem(models.Model):

    STATUS_CHOICES = [
        ('active', 'Active'),
        ('selected', 'Selected'),
        ('production', 'Production'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='items'
    )

    name = models.CharField(
        max_length=255
    )

    description = models.TextField(
        blank=True
    )

    quantity = models.PositiveIntegerField(
        default=1
    )

    status = models.CharField(
        max_length=50,
        choices=STATUS_CHOICES,
        default='active'
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self):
        return self.name


class ProjectAssignment(models.Model):

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="assignments"
    )

    membership = models.ForeignKey(
        "organizations.Membership",
        on_delete=models.CASCADE,
        related_name="project_assignments"
    )

    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_assignments"
    )

    status = models.CharField(
        max_length=50,
        default="active"
    )

    started_at = models.DateTimeField(
        default=timezone.now
    )

    ended_at = models.DateTimeField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["project"],
                condition=models.Q(status="active"),
                name="unique_active_project_assignment",
            )
        ]


    def __str__(self):

        return (
            f"{self.project.title} - "
            f"{self.membership.user.username}"
        )
class ProjectActivity(models.Model):

    EVENT_TYPES = [
        (
            "project.created",
            "Project created",
        ),
        (
            "project.sent_to_consultant",
            "Project sent to consultant",
        ),
        (
            "project.consultant_claimed",
            "Project claimed by consultant",
        ),
        (
            "project.consultant_reassigned",
            "Project consultant reassigned",
        ),
        (
            "project.designer_reassigned",
            "Project lead designer reassigned",
        ),
        (
            "project.designer_invited",
            "Designer invited to project",
        ),
        (
            "project.designer_invitation_viewed",
            "Designer invitation viewed",
        ),
        (
            "project.designer_invitation_accepted",
            "Designer invitation accepted",
        ),
        (
            "project.designer_invitation_rejected",
            "Designer invitation rejected",
        ),
        (
            "project.designer_invitation_expired",
            "Designer invitation expired",
        ),
        (
            "project.designer_invitation_closed",
            "Designer invitation closed",
        ),
        (
            "project.designer_call_requested",
            "Designer call requested",
        ),
        (
            "project.designer_call_approved",
            "Designer call approved",
        ),
        (
            "project.designer_call_rejected",
            "Designer call rejected",
        ),
        (
            "project.designer_call_published",
            "Designer call published",
        ),
        (
            "project.designer_call_closed",
            "Designer call closed",
        ),
        (
            "project.attachment_uploaded",
            "Project attachment uploaded",
        ),
        (
            "project.attachment_deleted",
            "Project attachment deleted",
        ),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="activities",
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="project_activities",
    )

    event_type = models.CharField(
        max_length=100,
        choices=EVENT_TYPES,
    )

    metadata = models.JSONField(
        default=dict,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:

        ordering = [
            "-created_at",
            "-id",
        ]

        indexes = [
            models.Index(
                fields=[
                    "project",
                    "-created_at",
                ]
            ),
            models.Index(
                fields=[
                    "event_type",
                    "-created_at",
                ]
            ),
        ]

    def __str__(self):

        return (
            f"{self.project_id} - "
            f"{self.event_type}"
        )


class SubProjectType(models.Model):

    name = models.CharField(
        max_length=100,
        unique=True
    )

    code = models.CharField(
        max_length=50,
        unique=True
    )

    description = models.TextField(
        blank=True
    )


    def __str__(self):
        return self.name



class SubProject(models.Model):

    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('tender', 'Tender'),
        ('selected', 'Workshop Selected'),
        ('production', 'Production'),
        ('qc', 'Quality Control'),
        ('completed', 'Completed'),
        ('blocked', 'Blocked'),
        ('cancelled', 'Cancelled'),
    ]


    project_item = models.ForeignKey(
        ProjectItem,
        on_delete=models.CASCADE,
        related_name='subprojects'
    )


    name = models.CharField(
        max_length=255
    )


    description = models.TextField(
        blank=True
    )


    subproject_type = models.ForeignKey(
        SubProjectType,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='subprojects'
    )


    status = models.CharField(
        max_length=50,
        choices=STATUS_CHOICES,
        default='draft'
    )


    assigned_organization = models.ForeignKey(
        Organization,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_subprojects'
    )


    quantity = models.PositiveIntegerField(
        default=1
    )


    created_at = models.DateTimeField(
        auto_now_add=True
    )


    updated_at = models.DateTimeField(
        auto_now=True
    )


    def __str__(self):
        return self.name




class SubProjectDependency(models.Model):


    DEPENDENCY_TYPES = [

        ('requires', 'Requires'),
        ('blocks', 'Blocks'),
        ('influences', 'Influences'),
        ('optional', 'Optional'),
        ('parallel', 'Parallel'),

    ]


    STATUS_CHOICES = [

        ('active', 'Active'),
        ('completed', 'Completed'),
        ('blocked', 'Blocked'),

    ]


    from_subproject = models.ForeignKey(
        SubProject,
        on_delete=models.CASCADE,
        related_name='outgoing_dependencies'
    )


    to_subproject = models.ForeignKey(
        SubProject,
        on_delete=models.CASCADE,
        related_name='incoming_dependencies'
    )


    dependency_type = models.CharField(
        max_length=50,
        choices=DEPENDENCY_TYPES,
        default='requires'
    )


    status = models.CharField(
        max_length=50,
        choices=STATUS_CHOICES,
        default='active'
    )


    delay_days = models.PositiveIntegerField(
        default=0
    )


    is_blocking = models.BooleanField(
        default=False
    )


    created_at = models.DateTimeField(
        auto_now_add=True
    )


    class Meta:

        constraints = [

            models.UniqueConstraint(
                fields=[
                    'from_subproject',
                    'to_subproject'
                ],
                name='unique_subproject_dependency'
            )

        ]


    def __str__(self):

        return (
            f"{self.from_subproject.name} -> "
            f"{self.to_subproject.name}"
        )

class ProjectZone(models.Model):

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="zones",
        null=True,
        blank=True
    )

    name = models.CharField(
        max_length=100
    )

    code = models.CharField(
        max_length=50
    )

    description = models.TextField(
        blank=True
    )

    x_position = models.IntegerField(
        default=0
    )

    y_position = models.IntegerField(
        default=0
    )

    order = models.PositiveIntegerField(
        default=0
    )

    is_active = models.BooleanField(
        default=True
    )


    class Meta:
        ordering = [
            "order",
            "id"
        ]


    def __str__(self):
        if self.project:
            return f"{self.project.title} - {self.name}"
        return self.name

class ProjectToken(models.Model):

    STATUS_CHOICES = [

        ('active', 'Active'),
        ('paused', 'Paused'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),

    ]


    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='tokens'
    )


    current_subproject = models.ForeignKey(
        SubProject,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tokens'
    )


    current_zone = models.ForeignKey(
        ProjectZone,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tokens'
    )


    title = models.CharField(
        max_length=255
    )


    description = models.TextField(
        blank=True
    )


    status = models.CharField(
        max_length=50,
        choices=STATUS_CHOICES,
        default='active'
    )


    position_x = models.FloatField(
        default=0
    )


    position_y = models.FloatField(
        default=0
    )


    created_at = models.DateTimeField(
        auto_now_add=True
    )


    updated_at = models.DateTimeField(
        auto_now=True
    )


    def __str__(self):
        return self.title
class ProjectRoad(models.Model):

    name = models.CharField(
        max_length=100
    )

    from_zone = models.ForeignKey(
        ProjectZone,
        on_delete=models.CASCADE,
        related_name="outgoing_roads"
    )

    to_zone = models.ForeignKey(
        ProjectZone,
        on_delete=models.CASCADE,
        related_name="incoming_roads"
    )

    direction = models.CharField(
        max_length=50,
        default="forward"
    )

    speed = models.FloatField(
        default=1.0
    )

    is_active = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )


    def __str__(self):
        return self.name

class ProjectMovement(models.Model):

    ACTION_CHOICES = [

        ("created", "Created"),
        ("moved", "Moved"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("assigned", "Assigned"),
        ("completed", "Completed"),

    ]


    token = models.ForeignKey(
        ProjectToken,
        on_delete=models.CASCADE,
        related_name="movements"
    )


    from_zone = models.ForeignKey(
        ProjectZone,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movement_from"
    )


    to_zone = models.ForeignKey(
        ProjectZone,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movement_to"
    )


    action = models.CharField(
        max_length=50,
        choices=ACTION_CHOICES,
        default="moved"
    )


    note = models.TextField(
        blank=True
    )


    created_at = models.DateTimeField(
        auto_now_add=True
    )


    def __str__(self):
        return f"{self.token.title} - {self.action}"

class ProjectVisual(models.Model):

    SHAPE_TYPES = [

        ('triangle', 'Triangle'),
        ('square', 'Square'),
        ('pentagon', 'Pentagon'),
        ('hexagon', 'Hexagon'),
        ('polygon', 'Polygon'),

    ]


    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='visuals'
    )


    name = models.CharField(
        max_length=100
    )


    shape_type = models.CharField(
        max_length=50,
        choices=SHAPE_TYPES,
        default='triangle'
    )


    color = models.CharField(
        max_length=50,
        default='blue'
    )


    size = models.PositiveIntegerField(
        default=1
    )


    rotation = models.IntegerField(
        default=0
    )


    # برای تنظیمات پیشرفته گرافیکی آینده
    visual_data = models.JSONField(
        default=dict,
        blank=True
    )


    # وضعیت زنده بودن آبجکت
    STATUS_CHOICES = [

        ('waiting', 'Waiting'),
        ('active', 'Active'),
        ('moving', 'Moving'),
        ('completed', 'Completed'),
        ('blocked', 'Blocked'),

    ]


    status = models.CharField(
        max_length=50,
        choices=STATUS_CHOICES,
        default='waiting'
    )


    current_zone = models.ForeignKey(
        ProjectZone,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="visual_objects"
    )


    position_x = models.FloatField(
        default=0
    )


    position_y = models.FloatField(
        default=0
    )


    is_active = models.BooleanField(
        default=True
    )


    created_at = models.DateTimeField(
        auto_now_add=True
    )


    updated_at = models.DateTimeField(
        auto_now=True
    )


    def __str__(self):

        return f"{self.project.title} - {self.name}"


class ProjectDesignerInvitation(models.Model):

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("viewed", "Viewed"),
        ("accepted", "Accepted"),
        ("rejected", "Rejected"),
        ("expired", "Expired"),
        ("closed", "Closed"),
    ]

    INVITER_ROLE_CHOICES = [
        ("customer", "Customer"),
        ("consultant", "Consultant"),
        ("workshop", "Workshop"),
        ("operations", "Operations"),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="designer_invitations",
    )

    membership = models.ForeignKey(
        "organizations.Membership",
        on_delete=models.PROTECT,
        related_name="project_designer_invitations",
    )

    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_designer_invitations",
    )

    inviter_role = models.CharField(
        max_length=20,
        choices=INVITER_ROLE_CHOICES,
    )

    request_description = models.TextField(
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending",
    )

    response_deadline = models.DateTimeField(
        null=True,
        blank=True,
    )

    viewed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    responded_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["-created_at", "-id"]

        constraints = [
            models.UniqueConstraint(
                fields=["project", "membership"],
                condition=models.Q(status__in=["pending", "viewed"]),
                name="uq_open_designer_invite",
            ),
        ]

        indexes = [
            models.Index(
                fields=["project", "status"],
                name="idx_des_inv_project_status",
            ),
            models.Index(
                fields=["membership", "status"],
                name="idx_des_inv_member_status",
            ),
        ]

    def __str__(self):
        return (
            f"Designer invitation: project {self.project_id}, "
            f"membership {self.membership_id}"
        )


class ProjectDesignerParticipation(models.Model):

    ROLE_CHOICES = [
        ("lead", "Lead Designer"),
        ("collaborator", "Collaborator"),
    ]

    STATUS_CHOICES = [
        ("active", "Active"),
        ("ended", "Ended"),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="designer_participations",
    )

    membership = models.ForeignKey(
        "organizations.Membership",
        on_delete=models.PROTECT,
        related_name="project_designer_participations",
    )

    invitation = models.OneToOneField(
        ProjectDesignerInvitation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="participation",
    )

    participation_role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default="lead",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="active",
    )

    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_designer_participations",
    )

    started_at = models.DateTimeField(
        auto_now_add=True,
    )

    ended_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["-started_at", "-id"]

        constraints = [
            models.UniqueConstraint(
                fields=["project", "membership"],
                condition=models.Q(status="active"),
                name="uq_proj_des_part_active",
            ),
            models.UniqueConstraint(
                fields=["project"],
                condition=models.Q(
                    status="active",
                    participation_role="lead",
                ),
                name="uq_proj_des_lead_active",
            ),
        ]

        indexes = [
            models.Index(
                fields=["project", "status"],
                name="idx_des_part_project_status",
            ),
            models.Index(
                fields=["membership", "status"],
                name="idx_des_part_member_status",
            ),
        ]

    def __str__(self):
        return (
            f"Designer {self.membership_id} - "
            f"project {self.project_id} ({self.participation_role})"
        )


class ProjectDesignerCallRequest(models.Model):

    STATUS_CHOICES = [
        ("pending_review", "Pending consultant review"),
        ("published", "Published"),
        ("rejected", "Rejected"),
        ("closed", "Closed"),
    ]

    REQUESTER_ROLE_CHOICES = [
        ("customer", "Customer"),
        ("workshop", "Workshop"),
        ("consultant", "Consultant"),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="designer_call_requests",
    )

    requester_membership = models.ForeignKey(
        "organizations.Membership",
        on_delete=models.PROTECT,
        related_name="designer_call_requests",
    )

    requester_role = models.CharField(
        max_length=20,
        choices=REQUESTER_ROLE_CHOICES,
    )

    description = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending_review",
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_designer_call_requests",
    )

    reviewed_membership = models.ForeignKey(
        "organizations.Membership",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_designer_call_requests",
    )

    reviewed_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project"],
                condition=models.Q(
                    status__in=["pending_review", "published"]
                ),
                name="uq_open_designer_call_request",
            ),
        ]
        indexes = [
            models.Index(
                fields=["project", "status"],
                name="idx_des_call_project_status",
            ),
        ]

    def __str__(self):
        return (
            f"Designer call request: project {self.project_id} "
            f"({self.status})"
        )
