from django.db.models import Q
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import UserAccount

from . import services
from .models import (
    ApplicationListing,
    Collection,
    DirectoryCategory,
    DirectoryRequest,
    ListingEvent,
    Review,
    ServiceListing,
    ServiceProvider,
    Subscription,
)


def _data(request) -> dict:
    return request.data.dict() if hasattr(request.data, "dict") else dict(request.data)


def _common(x, ctx) -> dict:
    return {
        "id": str(x.id), "name": x.name, "description": x.description,
        "category": {"id": str(x.category_id), "name": x.category.name} if x.category_id else None,
        "tags": x.tags, "website": x.website, "scope": x.scope, "scope_object_id": x.scope_object_id or None,
        "catalogue_owner": x.catalogue_owner.username, "service_owner": x.service_owner, "account_holder": x.account_holder,
        "catalogue_owner_name": _who(x.catalogue_owner),
        "administrator": x.administrator.username if x.administrator_id else None, "info_source": x.info_source,
        "vault_reference": x.vault_reference or None, "notes": x.notes, "is_archived": x.is_archived,
        "can_edit": services.can_edit(ctx, x),
    }


def _app(a, ctx) -> dict:
    return {
        **_common(a, ctx), "publisher": a.publisher, "platforms": a.platforms, "licence_type": a.licence_type,
        "subscription_model": a.subscription_model, "pricing_reference": a.pricing_reference,
        "documentation_url": a.documentation_url, "support_url": a.support_url,
        "known_limitations": a.known_limitations, "alternatives": a.alternatives,
        "status": a.status, "restrictions": a.restrictions, "status_reason": a.status_reason,
    }


def _provider(p, ctx, detail=False) -> dict:
    data = {
        **_common(p, ctx), "provider_type": p.provider_type, "contact_id": p.contact_id or None, "coverage": p.coverage,
        "operating_hours": p.operating_hours, "languages": p.languages, "status": p.status, "verification": p.verification,
    }
    if detail:
        data["services"] = [
            {"id": str(s.id), "name": s.name, "description": s.description, "areas_served": s.areas_served,
             "eligibility": s.eligibility, "availability": s.availability, "pricing": s.pricing,
             "booking_url": s.booking_url, "limitations": s.limitations}
            for s in p.services.filter(is_archived=False)
        ]
        data["verifications"] = [
            {"level": v.level, "what_was_checked": v.what_was_checked, "evidence": v.evidence,
             "checked_by": v.checked_by.username, "at": v.created_at, "valid_until": v.valid_until}
            for v in p.verifications.select_related("checked_by").order_by("-created_at")
        ]
    return data


def _get(request, model, listing_id):
    family = resolve_family_group(request)
    ctx = services.Ctx(request.user, family)
    x = model.objects.filter(id=listing_id, family_group=family).first()
    if x is None or not services.can_see(ctx, x):
        raise PermissionDeniedError("Not found.")
    return x, ctx


def _filter(items, params):
    if params.get("q"):
        q = params["q"].strip().lower()
        items = [x for x in items if q in x.name.lower() or q in x.description.lower() or q in " ".join(x.tags or [])]
    if params.get("category"):
        items = [x for x in items if str(x.category_id) == params["category"]]
    if params.get("tag"):
        items = [x for x in items if params["tag"].lower() in (x.tags or [])]
    if params.get("scope"):
        items = [x for x in items if x.scope == params["scope"]]
    if params.get("status"):
        items = [x for x in items if x.status == params["status"]]
    from apps.platform.common.api.filters import person_ids

    people = person_ids(params)  # who added or looks after it
    if people is not None:
        def linked(x):
            ids = {getattr(getattr(x, f, None), "person_id", None) for f in ("created_by", "catalogue_owner", "administrator")}
            return bool({str(i) for i in ids if i} & people)

        items = [x for x in items if linked(x)]
    return items


class CategoryView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        qs = DirectoryCategory.objects.filter(Q(family_group__isnull=True) | Q(family_group=family), is_archived=False)
        if request.query_params.get("kind"):
            qs = qs.filter(kind=request.query_params["kind"])
        return Response([{"id": str(c.id), "kind": c.kind, "name": c.name, "parent_id": str(c.parent_id) if c.parent_id else None} for c in qs])


class MyPermissionsView(APIView):
    def get(self, request):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        return Response({"administer": ctx.admin, "approve": ctx.approver, "verify": ctx.verifier, "block": ctx.blocker})


class ApplicationListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        ctx = services.Ctx(request.user, family)
        items = services.visible(account=request.user, family_group=family, model=ApplicationListing,
                                 include_archived=request.query_params.get("archived") in {"1", "true"})
        return Response([_app(a, ctx) for a in _filter(items, request.query_params)])

    def post(self, request):
        family = resolve_family_group(request)
        a = services.create_listing(account=request.user, family_group=family, model=ApplicationListing, data=_data(request))
        return Response(_app(a, services.Ctx(request.user, family)), status=status.HTTP_201_CREATED)


class ApplicationDetailView(APIView):
    def get(self, request, listing_id):
        a, ctx = _get(request, ApplicationListing, listing_id)
        return Response(_app(a, ctx))

    def patch(self, request, listing_id):
        a, ctx = _get(request, ApplicationListing, listing_id)
        return Response(_app(services.update_listing(account=request.user, listing=a, data=_data(request)), ctx))


class ApplicationStatusView(APIView):
    def post(self, request, listing_id):
        a, ctx = _get(request, ApplicationListing, listing_id)
        a = services.set_application_status(account=request.user, listing=a, status=request.data.get("status") or "",
                                            reason=request.data.get("reason") or "", restrictions=request.data.get("restrictions") or "")
        return Response(_app(a, ctx))


class ProviderListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        ctx = services.Ctx(request.user, family)
        items = services.visible(account=request.user, family_group=family, model=ServiceProvider,
                                 include_archived=request.query_params.get("archived") in {"1", "true"})
        return Response([_provider(p, ctx) for p in _filter(items, request.query_params)])

    def post(self, request):
        family = resolve_family_group(request)
        p = services.create_listing(account=request.user, family_group=family, model=ServiceProvider, data=_data(request))
        return Response(_provider(p, services.Ctx(request.user, family), True), status=status.HTTP_201_CREATED)


class ProviderDetailView(APIView):
    def get(self, request, listing_id):
        p, ctx = _get(request, ServiceProvider, listing_id)
        return Response(_provider(p, ctx, True))

    def patch(self, request, listing_id):
        p, ctx = _get(request, ServiceProvider, listing_id)
        return Response(_provider(services.update_listing(account=request.user, listing=p, data=_data(request)), ctx, True))


class ProviderStatusView(APIView):
    def post(self, request, listing_id):
        p, ctx = _get(request, ServiceProvider, listing_id)
        p = services.set_provider_status(account=request.user, provider=p, status=request.data.get("status") or "", reason=request.data.get("reason") or "")
        return Response(_provider(p, ctx, True))


class ProviderVerifyView(APIView):
    def post(self, request, listing_id):
        p, ctx = _get(request, ServiceProvider, listing_id)
        valid = parse_date(str(request.data.get("valid_until") or "")) if request.data.get("valid_until") else None
        services.verify_provider(account=request.user, provider=p, level=request.data.get("level") or "",
                                 what_was_checked=request.data.get("what_was_checked") or "", evidence=request.data.get("evidence") or "",
                                 valid_until=valid)
        p.refresh_from_db()
        return Response(_provider(p, ctx, True), status=status.HTTP_201_CREATED)


class ProviderServiceView(APIView):
    def post(self, request, listing_id):
        p, ctx = _get(request, ServiceProvider, listing_id)
        services.add_service(account=request.user, provider=p, data=_data(request))
        return Response(_provider(p, ctx, True), status=status.HTTP_201_CREATED)


class ShareView(APIView):
    model = None

    def post(self, request, listing_id):
        x, _ = _get(request, self.model, listing_id)
        recipient = UserAccount.objects.filter(username=(request.data.get("username") or "").strip()).first()
        if recipient is None:
            raise ValidationPlatformError("No such user.")
        services.share_listing(account=request.user, listing=x, recipient=recipient, remove=bool(request.data.get("remove")))
        return Response(status=status.HTTP_204_NO_CONTENT)


class ApplicationShareView(ShareView):
    model = ApplicationListing


class ProviderShareView(ShareView):
    model = ServiceProvider


class ArchiveView(APIView):
    model = None
    archived = True

    def post(self, request, listing_id):
        x, ctx = _get(request, self.model, listing_id)
        services.set_archived(account=request.user, listing=x, archived=self.archived, reason=request.data.get("reason") or "")
        return Response(status=status.HTTP_204_NO_CONTENT)


class ApplicationArchiveView(ArchiveView):
    model = ApplicationListing


class ApplicationRestoreView(ArchiveView):
    model, archived = ApplicationListing, False


class ProviderArchiveView(ArchiveView):
    model = ServiceProvider


class ProviderRestoreView(ArchiveView):
    model, archived = ServiceProvider, False


class HistoryView(APIView):
    model = None

    def get(self, request, listing_id):
        x, ctx = _get(request, self.model, listing_id)
        events = ListingEvent.objects.filter(family_group=x.family_group, object_type=self.model.__name__, object_id=str(x.id))
        return Response([{"action": e.action, "actor": e.actor.username if e.actor_id else None, "detail": e.detail, "at": e.created_at}
                         for e in events.select_related("actor")])


class ApplicationHistoryView(HistoryView):
    model = ApplicationListing


class ProviderHistoryView(HistoryView):
    model = ServiceProvider


def _review_payload(review) -> dict:
    return {
        "id": str(review.id),
        "application_id": str(review.application_id) if review.application_id else None,
        "provider_id": str(review.provider_id) if review.provider_id else None,
        "service_id": str(review.service_id) if review.service_id else None,
        "author": review.author.username,
        "rating": review.rating,
        "body": review.body,
        "advantages": review.advantages,
        "disadvantages": review.disadvantages,
        "use_cases": review.use_cases,
        "alternatives": review.alternatives,
        "basis": review.basis,
        "department_scope_note": review.department_scope_note,
        "moderation": review.moderation,
        "not_a_guarantee": Review.NOT_A_GUARANTEE,
        "revisions": [
            {
                "body": rev.body, "rating": rev.rating, "basis": rev.basis, "advantages": rev.advantages,
                "disadvantages": rev.disadvantages, "use_cases": rev.use_cases, "alternatives": rev.alternatives,
                "at": rev.created_at,
            }
            for rev in review.revisions.all()
        ],
    }


def _request_payload(req) -> dict:
    return {
        "id": str(req.id), "request_type": req.request_type, "requester": req.requester.username,
        "reason": req.reason, "intended_users": req.intended_users, "scope": req.scope,
        "scope_object_id": req.scope_object_id or None, "justification": req.justification,
        "estimated_cost": req.estimated_cost, "evidence": req.evidence, "alternatives": req.alternatives,
        "risks": req.risks, "status": req.status, "decision": req.decision or None, "rationale": req.rationale,
        "decided_by": req.decided_by.username if req.decided_by_id else None,
        "application_id": str(req.application_id) if req.application_id else None,
        "provider_id": str(req.provider_id) if req.provider_id else None,
        "effect": services.RECORD_ONLY,
        "effect_note": (
            "This records the decision only. It does not install an app, create a subscription, "
            "post money, grant access, or change a listing's status."
        ),
    }


def _subscription_payload(sub, ctx) -> dict:
    return {
        "id": str(sub.id), "name": sub.name,
        "application_id": str(sub.application_id) if sub.application_id else None,
        "provider_id": str(sub.provider_id) if sub.provider_id else None,
        "scope": sub.scope, "scope_object_id": sub.scope_object_id or None, "tier": sub.tier, "seats": sub.seats,
        "renewal_frequency": sub.renewal_frequency, "start_on": sub.start_on, "end_on": sub.end_on,
        "renewal_on": sub.renewal_on, "cancellation_deadline": sub.cancellation_deadline,
        "trial_ends_on": sub.trial_ends_on, "status": sub.status, "pricing_reference": sub.pricing_reference,
        "currency": sub.currency, "contract_reference": sub.contract_reference,
        "renewal_instructions": sub.renewal_instructions, "support_url": sub.support_url, "notes": sub.notes,
        "account_owner": sub.account_owner.username,
        "catalogue_administrator": sub.catalogue_administrator.username if sub.catalogue_administrator_id else None,
        "finance_reference": sub.finance_reference or None,
        "payment_confirmed": False,
        "payment_note": "Active status is not proof of payment. Payments are kept in Finance.",
        "can_edit": services.can_edit_subscription(ctx, sub),
        "last_reminded_on": sub.last_reminded_on,
    }


def _collection_payload(ctx, collection) -> dict:
    return {
        "id": str(collection.id), "name": collection.name, "kind": collection.kind,
        "owner": collection.owner.username, "can_edit": services.can_edit_collection(ctx, collection),
        "items": services.collection_items_for(ctx, collection),
    }


def _guide_payload(guide) -> dict:
    return {
        "id": str(guide.id), "kind": guide.kind, "title": guide.title, "body": guide.body,
        "version": guide.version, "author": guide.author.username, "reviewed_on": guide.reviewed_on,
    }


def _load_review(request, review_id):
    family = resolve_family_group(request)
    ctx = services.Ctx(request.user, family)
    review = Review.objects.filter(id=review_id, family_group=family).select_related(
        "author", "application", "provider", "service__provider"
    ).first()
    if review is None or not services.can_see_review(ctx, review):
        raise PermissionDeniedError("Not found.")
    return review


def _load_request(request, request_id):
    family = resolve_family_group(request)
    ctx = services.Ctx(request.user, family)
    req = DirectoryRequest.objects.filter(id=request_id, family_group=family).select_related("requester", "decided_by").first()
    if req is None or not services.can_see_request(ctx, req):
        raise PermissionDeniedError("Not found.")
    return req


def _load_subscription(request, subscription_id):
    family = resolve_family_group(request)
    ctx = services.Ctx(request.user, family)
    sub = Subscription.objects.filter(id=subscription_id, family_group=family).select_related(
        "account_owner", "catalogue_administrator"
    ).first()
    if sub is None or not services.can_see_subscription(ctx, sub):
        raise PermissionDeniedError("Not found.")
    return sub, ctx


def _load_collection(request, collection_id):
    family = resolve_family_group(request)
    ctx = services.Ctx(request.user, family)
    collection = Collection.objects.filter(id=collection_id, family_group=family).select_related("owner").first()
    if collection is None or not services.can_see_collection(ctx, collection):
        raise PermissionDeniedError("Not found.")
    return collection, ctx


def _user(username):
    account = UserAccount.objects.filter(username=(username or "").strip()).first()
    if account is None:
        raise ValidationPlatformError("No such user.")
    return account


class ApplicationReviewView(APIView):
    def get(self, request, listing_id):
        app, _ = _get(request, ApplicationListing, listing_id)
        return Response([_review_payload(r) for r in services.visible_reviews(account=request.user, application=app)])

    def post(self, request, listing_id):
        app, _ = _get(request, ApplicationListing, listing_id)
        review = services.create_review(account=request.user, application=app, data=_data(request))
        return Response(_review_payload(review), status=status.HTTP_201_CREATED)


class ProviderReviewView(APIView):
    def get(self, request, listing_id):
        provider, _ = _get(request, ServiceProvider, listing_id)
        return Response([_review_payload(r) for r in services.visible_reviews(account=request.user, provider=provider)])

    def post(self, request, listing_id):
        provider, _ = _get(request, ServiceProvider, listing_id)
        review = services.create_review(account=request.user, provider=provider, data=_data(request))
        return Response(_review_payload(review), status=status.HTTP_201_CREATED)


class ServiceReviewView(APIView):
    def _service(self, request, service_id):
        family = resolve_family_group(request)
        ctx = services.Ctx(request.user, family)
        service = ServiceListing.objects.filter(id=service_id, provider__family_group=family).select_related("provider").first()
        if service is None or not services.can_see(ctx, service.provider):
            raise PermissionDeniedError("Not found.")
        return service

    def get(self, request, service_id):
        service = self._service(request, service_id)
        return Response([_review_payload(r) for r in services.visible_reviews(account=request.user, service=service)])

    def post(self, request, service_id):
        service = self._service(request, service_id)
        review = services.create_review(account=request.user, service=service, data=_data(request))
        return Response(_review_payload(review), status=status.HTTP_201_CREATED)


class ReviewReviseView(APIView):
    def post(self, request, review_id):
        review = services.revise_review(account=request.user, review=_load_review(request, review_id), data=_data(request))
        return Response(_review_payload(review))


class ReviewModerateView(APIView):
    def post(self, request, review_id):
        review = _load_review(request, review_id)
        data = _data(request)
        if not data.get("basis") and not data.get("moderation"):
            raise ValidationPlatformError("Choose a moderation state.")
        if data.get("basis"):
            review = services.endorse_review(
                account=request.user, review=review, basis=data.get("basis") or "",
                department_scope_note=data.get("department_scope_note") or "",
            )
        if data.get("moderation"):
            review = services.moderate_review(account=request.user, review=review, moderation=data.get("moderation") or "")
        return Response(_review_payload(review))


class RequestListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        from apps.platform.common.api.filters import person_ids

        rows = services.visible_requests(account=request.user, family_group=family)
        people = person_ids(request.query_params)  # who asked
        if people is not None:
            rows = [r for r in rows if r.requester.person_id and str(r.requester.person_id) in people]
        if request.query_params.get("status"):
            rows = [r for r in rows if r.status in set(request.query_params["status"].split(","))]
        return Response([_request_payload(r) for r in rows])

    def post(self, request):
        family = resolve_family_group(request)
        req = services.submit_request(account=request.user, family_group=family, data=_data(request))
        return Response(_request_payload(req), status=status.HTTP_201_CREATED)


class RequestDecideView(APIView):
    def post(self, request, request_id):
        req = _load_request(request, request_id)
        data = _data(request)
        if data.get("status") == DirectoryRequest.Status.UNDER_REVIEW and not data.get("decision"):
            req = services.mark_request_under_review(account=request.user, request=req)
        else:
            req = services.decide_request(
                account=request.user, request=req, decision=data.get("decision") or "", rationale=data.get("rationale") or "",
            )
        return Response(_request_payload(req))


class RequestWithdrawView(APIView):
    def post(self, request, request_id):
        req = services.withdraw_request(account=request.user, request=_load_request(request, request_id))
        return Response(_request_payload(req))


class SubscriptionListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        ctx = services.Ctx(request.user, family)
        return Response([_subscription_payload(s, ctx) for s in services.visible_subscriptions(account=request.user, family_group=family)])

    def post(self, request):
        family = resolve_family_group(request)
        sub = services.create_subscription(account=request.user, family_group=family, data=_data(request))
        return Response(_subscription_payload(sub, services.Ctx(request.user, family)), status=status.HTTP_201_CREATED)


class SubscriptionDetailView(APIView):
    def get(self, request, subscription_id):
        sub, ctx = _load_subscription(request, subscription_id)
        return Response(_subscription_payload(sub, ctx))

    def patch(self, request, subscription_id):
        sub, ctx = _load_subscription(request, subscription_id)
        sub = services.update_subscription(account=request.user, subscription=sub, data=_data(request))
        return Response(_subscription_payload(sub, ctx))


class SubscriptionShareView(APIView):
    def post(self, request, subscription_id):
        sub, _ = _load_subscription(request, subscription_id)
        services.share_subscription(
            account=request.user, subscription=sub, recipient=_user(request.data.get("username")),
            remove=bool(request.data.get("remove")),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class CollectionListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        ctx = services.Ctx(request.user, family)
        return Response([_collection_payload(ctx, c) for c in services.visible_collections(account=request.user, family_group=family)])

    def post(self, request):
        family = resolve_family_group(request)
        collection = services.create_collection(account=request.user, family_group=family, data=_data(request))
        return Response(_collection_payload(services.Ctx(request.user, family), collection), status=status.HTTP_201_CREATED)


class CollectionItemView(APIView):
    def post(self, request, collection_id):
        collection, ctx = _load_collection(request, collection_id)
        data = _data(request)
        application = provider = None
        if data.get("application_id"):
            application, _ = _get(request, ApplicationListing, data["application_id"])
        if data.get("provider_id"):
            provider, _ = _get(request, ServiceProvider, data["provider_id"])
        services.add_collection_item(account=request.user, collection=collection, application=application, provider=provider)
        return Response(_collection_payload(ctx, collection), status=status.HTTP_201_CREATED)


class CollectionShareView(APIView):
    def post(self, request, collection_id):
        collection, _ = _load_collection(request, collection_id)
        services.share_collection(
            account=request.user, collection=collection, recipient=_user(request.data.get("username")),
            remove=bool(request.data.get("remove")),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ApplicationGuideView(APIView):
    def get(self, request, listing_id):
        app, _ = _get(request, ApplicationListing, listing_id)
        return Response([_guide_payload(g) for g in services.guides_for(account=request.user, application=app)])

    def post(self, request, listing_id):
        app, _ = _get(request, ApplicationListing, listing_id)
        guide = services.create_guide(account=request.user, application=app, data=_data(request))
        return Response(_guide_payload(guide), status=status.HTTP_201_CREATED)


def _who(account):
    from apps.surfaces.console import name_of

    return name_of(account)
