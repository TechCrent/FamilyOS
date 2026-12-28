from rest_framework import status
from rest_framework.response import Response
from apps.platform.common.paging import paged, wants_page
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import services as s
from .models import FamilyBranch, FamilyGroup, FamilyMembership


class MyFamiliesView(APIView):
    def get(self, request):
        from apps.surfaces.console import is_console_office

        if is_console_office(request.user):
            # ADR 0003: the console manages every family without belonging to any.
            return Response(
                [
                    {
                        "family_group_id": str(f.id),
                        "name": f.name,
                        "slug": f.slug,
                        "membership_status": "managed",
                        "branch": None,
                    }
                    for f in FamilyGroup.objects.filter(is_archived=False).order_by("name")
                ]
            )
        memberships = FamilyMembership.objects.filter(
            person=request.user.person,
            status=FamilyMembership.MembershipStatus.ACTIVE,
            is_archived=False,
        ).select_related("family_group", "branch")
        return Response(
            [
                {
                    "family_group_id": str(m.family_group_id),
                    "name": m.family_group.name,
                    "slug": m.family_group.slug,
                    "membership_status": m.status,
                    "branch": m.branch.name if m.branch else None,
                }
                for m in memberships
            ]
        )


class FamilyGroupDetailView(APIView):
    def get(self, request, family_id):
        try:
            family = FamilyGroup.objects.get(id=family_id, is_archived=False)
        except FamilyGroup.DoesNotExist as exc:
            raise PermissionDeniedError("Family group not found.") from exc
        from apps.platform.authz.services import has_active_membership

        if not has_active_membership(person=request.user.person, family_group=family):
            raise PermissionDeniedError("No active membership in this family group.")
        return Response(
            {
                "id": str(family.id),
                "name": family.name,
                "slug": family.slug,
                "description": family.description,
                "history": family.history,
                "status": family.status,
            }
        )


class FamilyMembersView(APIView):
    """The family directory (§3.7): filters by name, branch, generation,
    relationship, household, location, occupation, status, account and
    deceased; pending submissions only to managers and their submitter."""

    def get(self, request):
        family = resolve_family_group(request)
        rows = s.directory(request.user, family, request.query_params)
        if wants_page(request):
            # Page numbers: by name, so pages follow on.
            rows = sorted(rows, key=lambda m: ((m.get("display_name") or "").lower(), str(m.get("membership_id"))))
        return paged(request, rows)


class FamilyBranchesView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        branches = FamilyBranch.objects.filter(family_group=family, is_archived=False)
        return Response(
            [
                {
                    "id": str(b.id),
                    "name": b.name,
                    "description": b.description,
                    "parent_branch_id": str(b.parent_branch_id) if b.parent_branch_id else None,
                }
                for b in branches
            ]
        )

    def post(self, request):
        family = resolve_family_group(request)
        branch = s.create_branch(account=request.user, fg=family, name=request.data.get("name"),
                                 description=request.data.get("description") or "",
                                 parent_id=request.data.get("parent_branch_id"))
        return Response({"id": str(branch.id), "name": branch.name}, status=status.HTTP_201_CREATED)


class FamilyMembershipCreateView(APIView):
    """A member manager adds someone who already has a platform identity, by
    the public ID they shared. New people go through submit-person instead."""

    def post(self, request):
        family = resolve_family_group(request)
        public_id = request.data.get("public_id")
        if not public_id and request.data.get("person_id"):
            from apps.platform.identity.models import Person

            pid = request.data["person_id"]
            p = Person.objects.filter(id=pid).first() if s._is_uuid(pid) else None
            public_id = p.public_id if p else ""
        if not public_id:
            raise ValidationPlatformError("public_id is required.")
        m = s.add_existing_person(account=request.user, fg=family, public_id=public_id,
                                  status=request.data.get("status") or FamilyMembership.MembershipStatus.ACTIVE,
                                  branch_id=request.data.get("branch_id"), reason=request.data.get("reason") or "")
        return Response({"id": str(m.id), "status": m.status, "created": True}, status=status.HTTP_201_CREATED)


class FamilyMembershipStatusView(APIView):
    """Change membership status (§3.3) with history kept."""

    def post(self, request, membership_id):
        family = resolve_family_group(request)
        try:
            membership = FamilyMembership.objects.select_related("person").get(
                id=membership_id, family_group=family, is_archived=False)
        except FamilyMembership.DoesNotExist as exc:
            raise PermissionDeniedError("Membership not found.") from exc
        from_status = membership.status
        status = (request.data.get("status") or "").strip()
        if status == "deceased" and not membership.person.is_deceased and from_status != "pending":
            # A living member's death needs a second person or a vote.
            from . import life_status

            row = life_status.report(account=request.user, family_group=family, person=membership.person, kind="deceased",
                                     details=request.data.get("reason") or "",
                                     occurred_on=s._date(request.data.get("date_of_death"), "Date of death"))
            return Response({"id": str(membership.id), "from_status": from_status, "status": from_status,
                             "report": life_status.serialize(row, request.user)}, status=202)
        m = s.change_membership(account=request.user, fg=family, membership=membership,
                                status=(request.data.get("status") or "").strip(), reason=request.data.get("reason") or "",
                                date_of_death=request.data.get("date_of_death"), left_on=request.data.get("left_on"))
        return Response({"id": str(m.id), "from_status": from_status, "status": m.status})


class GenealogyNavigationView(APIView):
    """Explicit relationship navigation. Derived views must not overwrite records."""

    def get(self, request, person_id):
        from . import genealogy

        family = resolve_family_group(request)
        s.visible_person(request.user, family, person_id)
        return Response(
            {
                "person_id": str(person_id),
                "parents": genealogy.parents_of(family_group=family, person_id=person_id),
                "children": genealogy.children_of(family_group=family, person_id=person_id),
                "siblings": genealogy.siblings_of(family_group=family, person_id=person_id),
                "note": "Explicit relationships only; derived paths do not overwrite them.",
            }
        )


# --- profile photos (develop-readiness R3) ---------------------------------------------------------


def _photo_file(asset):
    from django.http import FileResponse

    response = FileResponse(asset.file.open("rb"), content_type=asset.content_type or "image/jpeg")
    response["Cache-Control"] = "private, no-cache"
    response["ETag"] = f'"{asset.id}"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


class MyBirthdayView(APIView):
    """Whether your birthday (day and month only) is on the Birthdays calendar. Yours to switch."""

    def _state(self, person):
        return {"on": (person.profile_privacy or {}).get("birthday_calendar") != "off", "has_birthday": person.date_of_birth is not None}

    def get(self, request):
        return Response(self._state(request.user.person))

    def patch(self, request):
        from . import services as families

        person = request.user.person
        families.set_birthday_on_calendar(person, request.data.get("on") in (True, "true", "True", 1, "1"))
        person.save(update_fields=["profile_privacy", "updated_at"])
        return Response(self._state(person))


class MyPhotoView(APIView):
    """Your own profile photo: see, set (multipart "photo") or remove it."""

    def get(self, request):
        from . import photos

        person = getattr(request.user, "person", None)
        if person is None or person.photo_id is None:
            raise PermissionDeniedError("No photo.")
        return _photo_file(person.photo)

    def post(self, request):
        from . import photos

        family = resolve_family_group(request)
        photos.set_own_photo(account=request.user, family_group=family, upload=request.FILES.get("photo"))
        return Response({"has_photo": True}, status=status.HTTP_201_CREATED)

    def delete(self, request):
        from . import photos

        family = resolve_family_group(request)
        photos.remove_own_photo(account=request.user, family_group=family)
        return Response({"has_photo": False})


class PersonPhotoView(APIView):
    """A family member's photo, for those who share the family with them."""

    def get(self, request, person_id):
        from . import photos

        family = resolve_family_group(request)
        return _photo_file(photos.photo_for(viewer=request.user, family_group=family, person_id=person_id))
