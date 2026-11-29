from django.urls import path

from .views import (
    ProjectListCreateView,
    ProjectDetailView,
    ProjectVisualListCreateView,
    ProjectVisualDetailView,
    ProjectTenderView,
    ProjectTenderSelectWinnerView,
    ProjectAttachmentListCreateView,
    ProjectFileCenterView,
    ProjectAttachmentDeleteView,
    DesignerProjectAttachmentDeleteView,
    WorkshopProjectAttachmentDeleteView,
    ProjectActivityListView,
    ProjectDesignerCallRequestListCreateView,
    ApproveProjectDesignerCallRequestView,
    RejectProjectDesignerCallRequestView,
    DesignerInvitationListView,
    ViewDesignerInvitationView,
    AcceptDesignerInvitationView,
    RejectDesignerInvitationView,
    SendProjectToConsultantView,
    ConsultantDashboardView,
    ConsultantQueueView,
    ConsultantClaimView,
    ConsultantMyProjectsView,
    ConsultantStandardizationView,
    CustomerStandardizationView,
    SendStandardizationToCustomerView,
    CustomerSpecificationReviewView,
    CustomerStandardizationGlobalReviewView,
    ProjectMembersView,
)


urlpatterns = [

    path(
        "",
        ProjectListCreateView.as_view(),
        name="project-list",
    ),

    # =====================================
    # CONSULTANT QUEUE
    # =====================================
    path(
        "consultant/dashboard/",
        ConsultantDashboardView.as_view(),
        name="consultant-dashboard",
    ),
    path(
        "consultant/queue/",
        ConsultantQueueView.as_view(),
        name="consultant-queue",
    ),
    path(
        "consultant/my-projects/",
        ConsultantMyProjectsView.as_view(),
        name="consultant-my-projects",
    ),
    # =====================================
    # CONSULTANT CLAIM
    # =====================================

    path(
        "<int:pk>/consultant/claim/",
        ConsultantClaimView.as_view(),
        name="consultant-claim",
    ),
    # =====================================
    # CONSULTANT STANDARDIZATION
    # =====================================

    path(
        "<int:pk>/standardization/",
        ConsultantStandardizationView.as_view(),
        name="consultant-standardization",
    ),
    # =====================================
    # CUSTOMER STANDARDIZATION
    # =====================================

    path(
        "<int:pk>/standardization/view/",
        CustomerStandardizationView.as_view(),
        name="customer-standardization-view",
    ),
    path(
        "<int:pk>/standardization/send/",
        SendStandardizationToCustomerView.as_view(),
        name="send-standardization-to-customer",
    ),
    path(
        "<int:pk>/standardization/global-review/",
        CustomerStandardizationGlobalReviewView.as_view(),
        name="customer-standardization-global-review",
    ),



    # =====================================
    # PROJECT TENDER
    # =====================================

    path(
        "<int:pk>/tender/",
        ProjectTenderView.as_view(),
        name="project-tender",
    ),

    path(
        "<int:pk>/tender/select/",
        ProjectTenderSelectWinnerView.as_view(),
        name="project-tender-select-winner",
    ),

    path(
        "<int:pk>/send-to-consultant/",
        SendProjectToConsultantView.as_view(),
        name="project-send-consultant",
    ),

    path(
        "<int:pk>/members/",
        ProjectMembersView.as_view(),
        name="project-members",
    ),
    path(
        "<int:pk>/activity/",
        ProjectActivityListView.as_view(),
        name="project-activity",
    ),
    # =====================================
    # PUBLIC DESIGNER CALL REQUESTS
    # =====================================
    path(
        "<int:pk>/designer-call-requests/",
        ProjectDesignerCallRequestListCreateView.as_view(),
        name="project-designer-call-requests",
    ),
    path(
        "<int:pk>/designer-call-requests/<int:request_id>/approve/",
        ApproveProjectDesignerCallRequestView.as_view(),
        name="project-designer-call-request-approve",
    ),
    path(
        "<int:pk>/designer-call-requests/<int:request_id>/reject/",
        RejectProjectDesignerCallRequestView.as_view(),
        name="project-designer-call-request-reject",
    ),

    # =====================================
    # DESIGNER INVITATIONS
    # =====================================
    path(
        "designer/invitations/",
        DesignerInvitationListView.as_view(),
        name="designer-invitation-list",
    ),
    path(
        "designer/invitations/<int:invitation_id>/view/",
        ViewDesignerInvitationView.as_view(),
        name="designer-invitation-view",
    ),
    path(
        "designer/invitations/<int:invitation_id>/accept/",
        AcceptDesignerInvitationView.as_view(),
        name="designer-invitation-accept",
    ),
    path(
        "designer/invitations/<int:invitation_id>/reject/",
        RejectDesignerInvitationView.as_view(),
        name="designer-invitation-reject",
    ),

    # =====================================
    # PROJECT DETAIL
    # =====================================

    path(
        "<int:pk>/",
        ProjectDetailView.as_view(),
        name="project-detail",
    ),

    # =====================================
    # PROJECT VISUALS
    # =====================================

    path(
        "visuals/",
        ProjectVisualListCreateView.as_view(),
        name="visual-list",
    ),

    path(
        "visuals/<int:pk>/",
        ProjectVisualDetailView.as_view(),
        name="visual-detail",
    ),

    # =====================================
    # PROJECT ATTACHMENTS
    # =====================================

    path(
        "<int:pk>/attachments/",
        ProjectAttachmentListCreateView.as_view(),
        name="project-attachment-create",
    ),
	path(
        "<int:pk>/files/",
        ProjectFileCenterView.as_view(),
        name="project-file-center",
    ),

	path(
        "<int:project_id>/attachments/<int:pk>/delete/",
        ProjectAttachmentDeleteView.as_view(),
        name="project-attachment-delete",
    ),

	path(
        "<int:project_id>/attachments/<int:pk>/workshop-delete/",
        WorkshopProjectAttachmentDeleteView.as_view(),
        name="workshop-project-attachment-delete",
    ),

    path(
        "<int:project_id>/attachments/<int:pk>/designer-delete/",
        DesignerProjectAttachmentDeleteView.as_view(),
        name="designer-project-attachment-delete",
    ),

    path(
        "specifications/<int:pk>/standardization/review/",
        CustomerSpecificationReviewView.as_view(),
        name="customer-specification-review",
    ),

]
