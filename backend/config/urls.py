from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.departments.ops.views import ReadinessView
from apps.platform.updates.views import GetAppsView, GetFamilyAiView

urlpatterns = [
    path("api/v1/", include("apps.platform.common.urls")),
    path("api/v1/auth/", include("apps.platform.authn.urls")),
    path("api/v1/family-web/", include("apps.platform.family_web.urls")),
    path("api/v1/identity/", include("apps.platform.identity.urls")),
    path("api/v1/families/", include("apps.departments.families.urls")),
    path("api/v1/authz/", include("apps.platform.authz.urls")),
    path("api/v1/audit/", include("apps.platform.audit.urls")),
    path("api/v1/activity/", include("apps.platform.activity.urls")),
    path("api/v1/notifications/", include("apps.platform.notifications.urls")),
    path("api/v1/search/", include("apps.platform.search.urls")),
    path("api/v1/navigation/", include("apps.platform.navigation.urls")),
    path("api/v1/commands/", include("apps.platform.commands.urls")),
    path("api/v1/approvals/", include("apps.platform.approvals.urls")),
    path("api/v1/dashboards/", include("apps.departments.dashboards.urls")),
    path("api/v1/files/", include("apps.platform.files.urls")),
    path("api/v1/apps/", include("apps.platform.updates.urls")),
    path("get/<str:token>", GetAppsView.as_view(), name="get-apps-short"),  # the download link people send each other
    re_path(r"^get/(?P<token>[^/]+)/familyai/page/?$", GetFamilyAiView.as_view(), name="get-familyai"),  # FamilyAI alone
    path("api/v1/contacts/", include("apps.departments.contacts.urls")),
    path("api/v1/social/", include("apps.departments.social.urls")),
    path("api/v1/properties/", include("apps.departments.properties.urls")),
    path("api/v1/businesses/", include("apps.departments.businesses.urls")),
    path("api/v1/places/", include("apps.departments.places.urls")),
    path("api/v1/deals/", include("apps.departments.deals.urls")),
    path("api/v1/finance/", include("apps.departments.finance.urls")),
    path("api/v1/workflows/", include("apps.platform.workflows.urls")),
    path("api/v1/assistant/", include("apps.platform.assistant.urls")),
    path("api/v1/documents/", include("apps.departments.documents.urls")),
    path("api/v1/calendar/", include("apps.departments.calendars.urls")),
    path("api/v1/tasks/", include("apps.departments.tasks.urls")),
    path("api/v1/messages/", include("apps.departments.messaging.urls")),
    path("api/v1/vault/", include("apps.departments.vault.urls")),
    path("api/v1/ops/", include("apps.departments.ops.urls")),
    path("api/v1/governance/", include("apps.departments.governance.urls")),
    path("api/v1/welfare/", include("apps.departments.welfare.urls")),
    path("api/v1/education/", include("apps.departments.education.urls")),
    path("api/v1/households/", include("apps.departments.households.urls")),
    path("api/v1/directory/", include("apps.departments.directory.urls")),
    path("api/v1/analytics/", include("apps.departments.analytics.urls")),
    path("api/v1/circle/", include("apps.departments.circle.urls")),
    path("api/v1/health/ready/", ReadinessView.as_view(), name="health-ready"),
]

# The API map and its browser are for development only; a real server doesn't publish them.
if settings.DEBUG:
    urlpatterns += [
        path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
        path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    ]

# Uploaded files are deliberately not served from MEDIA_URL, even in DEBUG:
# anyone with a link could download them without signing in. Files are
# downloaded only through access-checked endpoints (D11 §22.1).

# The Django admin registers nothing of the app's own, so it is mounted in development only.
# Production also blocks /admin at the proxy (deploy/Caddyfile).
if settings.DEBUG:
    urlpatterns.insert(0, path("admin/", admin.site.urls))
