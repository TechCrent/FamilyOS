from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person, UserAccount

from . import services as svc
from .place_fields import place_fields
from .models import (
    Appointment,
    Business,
    BusinessMember,
    BusinessOwnershipInterest,
    BusinessProject,
    CommercialContract,
    CommercialParty,
    EntityRelationship,
    OwnershipChange,
    ProjectMilestone,
    SharedService,
)


def _s(v):
    return str(v) if v is not None else None


def _user(username):
    return UserAccount.objects.filter(username=username or "").select_related("person").first()


def _person(pid):
    if not pid:
        return None
    p = Person.objects.filter(id=pid).first() if svc._uuid(pid) else None
    if p is None:
        raise ValidationPlatformError("Person not found.")
    return p


def _name(person):
    return person.display_name if person else None


def basic(b, acts, account=None) -> dict:
    d = {"id": str(b.id), "public_id": b.public_id, "name": b.name, "structure": b.structure, "structure_label": b.get_structure_display(),
            "industry": b.industry, "sector": b.sector, "status": b.status, "status_label": b.get_status_display(),
            "review_status": b.review_status, "country": b.country, "my_access": sorted(acts),
            # Whose it is, in lists.
            "registered_by": _person_of(b.proposed_by)}
    if account is not None:
        d.update(place_fields(b, acts, account))
    return d


def _person_of(account):
    from apps.surfaces.console import name_of

    return name_of(account)


def interest_dict(i) -> dict:
    return {"id": str(i.id), "kind": i.kind, "kind_label": i.get_kind_display(), "holder": i.holder_name or _name(i.holder_person) or "",
            "share_percentage": _s(i.share_percentage), "voting_percentage": _s(i.voting_percentage), "shares": _s(i.shares),
            "share_class": i.share_class, "verification_status": i.verification_status,
            "verified_by": i.verified_by.username if i.verified_by_id else None, "verification_basis": i.verification_basis,
            "recorded_by": i.recorded_by.username if i.recorded_by_id else None, "ended_on": i.ended_on, "history": i.history}


def change_dict(c) -> dict:
    return {"id": str(c.id), "from": (c.from_interest.holder_name or _name(c.from_interest.holder_person)) if c.from_interest_id else None,
            "to": c.to_holder_name or _name(c.to_holder_person), "percentage": str(c.percentage), "voting_percentage": _s(c.voting_percentage),
            "value": _s(c.value), "currency": c.currency, "effective_on": c.effective_on, "reason": c.reason, "status": c.status,
            "proposed_by": c.proposed_by.username if c.proposed_by_id else None,
            "decided_by": c.decided_by.username if c.decided_by_id else None, "decision_note": c.decision_note}


def _book_id_for(account, b):
    """Its book's id, only for someone who may see that book: seeing the business shows nothing of its money."""
    if not b.finance_entity_id:
        return None
    from apps.departments.finance.models import FinancialEntity
    from apps.departments.finance.services import access_of

    book = FinancialEntity.objects.filter(id=b.finance_entity_id, family_group_id=b.family_group_id).first()
    return str(book.id) if book is not None and access_of(account, book).summary else None


def detail(b, acts, account) -> dict:
    d = basic(b, acts, account)
    mine = svc.membership(account, b)
    # Your own place in the workspace, if you have one (Family Circle shows this).
    d["my_membership"] = ({"role": mine.role, "role_label": mine.get_role_display(), "modules": mine.modules,
                           "expires_on": mine.expires_on, "can_edit": mine.can_edit} if mine else None)
    pending = b.review_status in ("pending", "needs_information")
    d["can_review"] = pending and "review" in acts
    # While it waits for the sender, the only decision left is to reject it.
    d["review_decisions"] = (["reject"] if b.review_status == "needs_information" else ["approve", "reject", "needs_information"]) if d["can_review"] else []
    d["can_resubmit"] = b.review_status == "needs_information" and (
        b.proposed_by_id == account.id or bool(mine and mine.role == "owner"))
    d["note"] = "Registering a business or a claim doesn't establish ownership. Workspace roles, ownership and legal appointments are separate."
    can = lambda m: f"read:{m}" in acts
    if b.proposed_by_id == account.id or "review" in acts or can("registry"):
        d.update(description=b.description, registered_name=b.registered_name, trading_names=b.trading_names,
                 registration_number=b.registration_number, review_note=b.review_note,
                 proposed_by=b.proposed_by.username if b.proposed_by_id else None)
    if can("registry"):
        d.update(tax_identifier=b.tax_identifier, registered_address=b.registered_address, established_on=b.established_on,
                 countries_of_operation=b.countries_of_operation, modules=b.modules, finance_entity_id=_book_id_for(account, b),
                 units=[{"id": str(u.id), "kind": u.kind, "name": u.name, "address": u.address} for u in b.units.all()],
                 relationships=[{"id": str(r.id), "entity": r.legal_entity.name, "kind": r.kind, "kind_label": r.get_kind_display(),
                                 "registration_number": r.legal_entity.registration_number, "starts_on": r.starts_on, "ends_on": r.ends_on}
                                for r in b.relationships.select_related("legal_entity")],
                 members=[{"id": str(m.id), "username": m.account.username, "role": m.role, "role_label": m.get_role_display(),
                           "modules": m.modules, "expires_on": m.expires_on, "profession": m.profession, "organisation": m.organisation}
                          for m in svc.active_members(b).select_related("account")],
                 events=[{"at": e.created_at, "by": e.actor.username if e.actor_id else None, "action": e.action, "to": e.to_status,
                          "note": e.note} for e in b.events.select_related("actor").order_by("-created_at")[:100]])
    if can("ownership"):
        d["interests"] = [interest_dict(i) for i in b.ownership_interests.filter(is_archived=False).select_related("holder_person", "verified_by", "recorded_by")]
        d["changes"] = [change_dict(c) for c in b.ownership_changes.select_related("from_interest", "proposed_by", "decided_by")]
    elif "verify" in acts:
        d["interests"] = [interest_dict(i) for i in b.ownership_interests.filter(verification_status__in=["reported", "under_review"])]
        d["changes"] = [change_dict(c) for c in b.ownership_changes.filter(status="proposed")]
    if can("governance"):
        d["appointments"] = [{"id": str(a.id), "role": a.role, "role_label": a.get_role_display(), "who": _name(a.person) or a.name,
                              "starts_on": a.starts_on, "ends_on": a.ends_on, "basis": a.basis, "authority": a.authority,
                              "removal_reason": a.removal_reason} for a in b.appointments.select_related("person")]
    if can("compliance"):
        today = timezone.localdate()
        d["licences"] = [{"id": str(x.id), "kind": x.kind, "name": x.name, "authority": x.authority, "reference": x.reference,
                          "expires_on": x.expires_on, "renewed": bool(x.renewed_by_id),
                          "state": "expired" if x.expires_on and x.expires_on < today and not x.renewed_by_id
                          else "expiring" if x.expires_on and (x.expires_on - today).days <= 30 and not x.renewed_by_id else "ok"}
                         for x in b.licences.all()]
    if "manage" in acts:
        # A provider the viewer can't see is never named (it may be someone's private business).
        d["services_received"] = [{"id": str(s.id), "provider": s.provider.name if "basic" in svc.actions_for(account, s.provider) else "A private business",
                                   "service": s.service, "modules": s.modules,
                                   "review_on": s.review_on, "ended": bool(s.terminated_at)} for s in b.services_received.select_related("provider")]
    if can("contracts"):
        notes = svc.sees_commercial_notes(account, b)
        d["commercial_notes"] = notes
        d["commercial_note"] = "A contract record is not a signed legal instrument, and it is not posted to Finance."
        d["parties"] = [party_public(p, notes) for p in b.parties.all()]
        d["contracts"] = [contract_public(c) for c in b.contracts.select_related("party", "owner")]
    if can("projects"):
        d["projects"] = [project_public(p) for p in b.projects.prefetch_related("members", "milestones").select_related("lead")]
    return d


def _get(request, business_id, look=False):
    load = svc.read_business if look else svc.get_business
    return load(account=request.user, family_group=resolve_family_group(request), business_id=business_id)


def _respond(request, b, code=status.HTTP_200_OK):
    b.refresh_from_db()
    return Response(detail(b, svc.actions_for(request.user, b), request.user), status=code)


def _admin_filters(rows, params):
    """The administrator view's filters. They only narrow.

    Business workspaces are private to the business, so
    the person filter matches only the family registry: who registered the business.
    Who works in a business or holds a share is workspace information.
    """
    from apps.platform.common.api.filters import person_ids

    people = person_ids(params)
    if people is not None:
        rows = [(b, a) for b, a in rows if b.proposed_by_id and str(b.proposed_by.person_id) in people]
    for name, attr in (("status", "status"), ("review", "review_status")):
        if params.get(name):
            wanted = set(params[name].split(","))
            rows = [(b, a) for b, a in rows if getattr(b, attr) in wanted]
    if params.get("industry"):
        needle = params["industry"].strip().lower()
        rows = [(b, a) for b, a in rows if needle in (b.industry or "").lower()]
    return rows


class BusinessListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        rows = _admin_filters(list(svc.visible_businesses(account=request.user, family_group=family)), request.query_params)
        return Response([basic(b, a, request.user) for b, a in rows])

    def post(self, request):
        family = resolve_family_group(request)
        d = request.data
        b = svc.propose_business(account=request.user, family_group=family, name=d.get("name") or "", description=d.get("description") or "",
                                 industry=d.get("industry") or "", country=d.get("country") or "",
                                 confirm_duplicate=bool(d.get("confirm_duplicate")),
                                 run_by_person=_person(d.get("run_by_person_id") or d.get("owner_person_id")),
                                 ownership_choice=d.get("ownership_choice") or "", owner_person=_person(d.get("owner_person_id")),
                                 **{k: d.get(k) for k in ("structure", "registered_name", "sector", "registration_number", "tax_identifier",
                                                          "registered_address", "established_on", "trading_names") if k in d})
        return _respond(request, b, status.HTTP_201_CREATED)


class BusinessDetailView(APIView):
    def get(self, request, business_id):
        b, acts = _get(request, business_id, look=True)
        return Response(detail(b, acts, request.user))

    def patch(self, request, business_id):
        b, _ = _get(request, business_id)
        svc.update_business(account=request.user, business=b, changes=dict(request.data))
        return _respond(request, b)


class BusinessInterestCreateView(APIView):
    def post(self, request, business_id):
        b, _ = _get(request, business_id)
        d = request.data
        i = svc.add_reported_interest(account=request.user, business=b, holder_person=_person(d.get("holder_person_id")),
                                      holder_name=d.get("holder_name") or "", share_percentage=d.get("share_percentage"),
                                      notes=d.get("notes") or "", kind=d.get("kind") or "shareholder", voting_percentage=d.get("voting_percentage"),
                                      shares=d.get("shares"), share_class=d.get("share_class") or "", acquired_on=d.get("acquired_on"),
                                      acquisition_cost=d.get("acquisition_cost"), currency=d.get("currency") or "",
                                      evidence_document_id=d.get("evidence_document_id"))
        return Response({"id": str(i.id), "verification_status": i.verification_status,
                         "note": "Interest reported; independent verification is required."}, status=status.HTTP_201_CREATED)


class BusinessActionView(APIView):
    def post(self, request, business_id, action):
        b, _ = _get(request, business_id)
        d, me = request.data, request.user

        def row(model, **extra):
            obj = model.objects.filter(id=d.get("id"), **extra).first() if svc._uuid(d.get("id")) else None
            if obj is None:
                raise PermissionDeniedError("Not found.")
            return obj

        if action == "review":
            svc.review_registration(account=me, business=b, decision=d.get("decision") or "", note=d.get("note") or "")
        elif action == "resubmit":
            svc.resubmit(account=me, business=b, note=d.get("note") or "")
        elif action == "status":
            svc.set_status(account=me, business=b, status=d.get("status") or "", note=d.get("note") or "")
        elif action == "modules":
            svc.set_modules(account=me, business=b, modules=d.get("modules") or [])
        elif action == "unit":
            svc.add_unit(account=me, business=b, kind=d.get("kind") or "", name=d.get("name") or "", address=d.get("address") or "")
        elif action == "legal-entity":
            svc.register_legal_entity(account=me, family_group=b.family_group, business=b, name=d.get("name") or "",
                                      legal_form=d.get("legal_form") or "", registration_number=d.get("registration_number") or "",
                                      jurisdiction=d.get("jurisdiction") or "", relationship=d.get("relationship") or "operates",
                                      starts_on=d.get("starts_on"))
        elif action == "end-relationship":
            svc.end_relationship(account=me, relationship=row(EntityRelationship, business=b), note=d.get("note") or "")
        elif action == "member":
            who = _user(d.get("username"))
            if who is None:
                raise ValidationPlatformError("No such user.")
            svc.add_member(account=me, business=b, member=who, role=d.get("role") or "", modules=d.get("modules") or [],
                           expires_on=d.get("expires_on"), profession=d.get("profession") or "", organisation=d.get("organisation") or "",
                           purpose=d.get("purpose") or "", can_edit=bool(d.get("can_edit")))
        elif action == "end-member":
            svc.end_member(account=me, business=b, member_row=row(BusinessMember, business=b), reason=d.get("reason") or "")
        elif action == "verify-interest":
            svc.verify_interest(account=me, interest=row(BusinessOwnershipInterest, business=b), decision=d.get("decision") or "",
                                basis=d.get("basis") or "")
        elif action == "propose-change":
            src = BusinessOwnershipInterest.objects.filter(id=d.get("from_interest_id"), business=b).first() if svc._uuid(d.get("from_interest_id")) else None
            if src is None:
                raise ValidationPlatformError("Choose the interest it comes from.")
            svc.propose_change(account=me, business=b, from_interest=src, percentage=d.get("percentage"), effective_on=d.get("effective_on"),
                               reason=d.get("reason") or "", to_holder_person=_person(d.get("to_holder_person_id")),
                               to_holder_name=d.get("to_holder_name") or "", voting_percentage=d.get("voting_percentage"),
                               value=d.get("value"), currency=d.get("currency") or "")
        elif action == "decide-change":
            svc.decide_change(account=me, change=row(OwnershipChange, business=b), approve=bool(d.get("approve")), note=d.get("note") or "")
        elif action == "appoint":
            svc.appoint(account=me, business=b, role=d.get("role") or "", starts_on=d.get("starts_on"), basis=d.get("basis") or "",
                        person=_person(d.get("person_id")), name=d.get("name") or "", authority=d.get("authority") or "")
        elif action == "end-appointment":
            svc.end_appointment(account=me, appointment=row(Appointment, business=b), reason=d.get("reason") or "")
        elif action == "licence":
            svc.add_licence(account=me, business=b, kind=d.get("kind") or "", name=d.get("name") or "", authority=d.get("authority") or "",
                            reference=d.get("reference") or "", issued_on=d.get("issued_on"), expires_on=d.get("expires_on"))
        elif action == "service":
            provider = Business.objects.filter(id=d.get("provider_id"), family_group=b.family_group).first() if svc._uuid(d.get("provider_id")) else None
            if provider is None:
                raise ValidationPlatformError("Choose the provider business.")
            svc.arrange_service(account=me, client=b, provider=provider, service=d.get("service") or "", modules=d.get("modules") or [],
                                review_on=d.get("review_on"), ends_on=d.get("ends_on"))
        elif action == "end-service":
            svc.end_service(account=me, service=row(SharedService, client=b), reason=d.get("reason") or "")
        elif action == "finance":
            svc.link_finance(account=me, business=b, entity_id=d.get("entity_id"), reason=d.get("reason") or "")
        else:
            raise ValidationPlatformError("Unknown action.")
        return _respond(request, b)


def party_public(p, notes: bool) -> dict:
    d = {"id": str(p.id), "name": p.name, "kind": p.kind, "kind_label": p.get_kind_display(),
         "contact_id": p.contact_id or None, "status": p.status}
    if notes:
        d["private_notes"] = p.private_notes
    return d


def contract_public(c) -> dict:
    return {"id": str(c.id), "title": c.title, "party_id": str(c.party_id) if c.party_id else None,
            "party_name": c.party.name if c.party_id else None, "kind": c.kind, "kind_label": c.get_kind_display(),
            "status": c.status, "starts_on": c.starts_on, "ends_on": c.ends_on, "value_reference": c.value_reference,
            "document_id": c.document_id or None, "owner": c.owner.username if c.owner_id else None,
            "posted_to_finance": False}


def project_public(p) -> dict:
    return {"id": str(p.id), "name": p.name, "status": p.status, "lead": p.lead.username if p.lead_id else None,
            "starts_on": p.starts_on, "ends_on": p.ends_on, "members": sorted(a.username for a in p.members.all()),
            "task_id": p.task_id or None, "completion_note": p.completion_note, "cancel_reason": p.cancel_reason,
            "milestones": [{"id": str(m.id), "name": m.name, "due_on": m.due_on, "status": m.status} for m in p.milestones.all()],
            "history": p.history}


def _open(request, business_id, module):
    try:
        b, acts = _get(request, business_id)
    except PermissionDeniedError as exc:
        raise NotFound("Not found.") from exc
    if f"read:{module}" not in acts:
        raise NotFound("Not found.")
    return b, acts


def _usernames(value):
    if value in (None, ""):
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return [str(part).strip() for part in value if str(part).strip()]


def _accounts(value):
    out = []
    for username in _usernames(value):
        who = _user(username)
        if who is None:
            raise ValidationPlatformError("No such user.")
        out.append(who)
    return out


def _party_row(business, party_id):
    row = CommercialParty.objects.filter(id=party_id, business=business).first() if svc._uuid(party_id) else None
    if row is None:
        raise NotFound("Not found.")
    return row


def _contract_row(business, contract_id):
    row = CommercialContract.objects.filter(id=contract_id, business=business).select_related("party", "owner").first() if svc._uuid(contract_id) else None
    if row is None:
        raise NotFound("Not found.")
    return row


def _project_row(business, project_id):
    row = BusinessProject.objects.filter(id=project_id, business=business).prefetch_related("members", "milestones").select_related("lead").first() if svc._uuid(project_id) else None
    if row is None:
        raise NotFound("Not found.")
    return row


class PartyListCreateView(APIView):
    def get(self, request, business_id):
        b, _ = _open(request, business_id, "contracts")
        notes = svc.sees_commercial_notes(request.user, b)
        return Response([party_public(p, notes) for p in b.parties.all()])

    def post(self, request, business_id):
        b, _ = _open(request, business_id, "contracts")
        d = request.data
        party = svc.add_party(account=request.user, business=b, name=d.get("name") or "", kind=d.get("kind") or "",
                              contact_id=d.get("contact_id") or "", status=d.get("status") or "active",
                              private_notes=d.get("private_notes") or "")
        return Response(party_public(party, svc.sees_commercial_notes(request.user, b)), status=status.HTTP_201_CREATED)


class PartyDetailView(APIView):
    def get(self, request, business_id, party_id):
        b, _ = _open(request, business_id, "contracts")
        return Response(party_public(_party_row(b, party_id), svc.sees_commercial_notes(request.user, b)))

    def patch(self, request, business_id, party_id):
        b, _ = _open(request, business_id, "contracts")
        d = request.data
        changes = {k: d.get(k) for k in ("name", "kind", "status", "contact_id", "private_notes") if k in d}
        party = svc.update_party(account=request.user, party=_party_row(b, party_id), changes=changes)
        return Response(party_public(party, svc.sees_commercial_notes(request.user, b)))


class ContractListCreateView(APIView):
    def get(self, request, business_id):
        b, _ = _open(request, business_id, "contracts")
        return Response([contract_public(c) for c in b.contracts.select_related("party", "owner")])

    def post(self, request, business_id):
        b, _ = _open(request, business_id, "contracts")
        d = request.data
        party = None
        if d.get("party_id"):
            party = _party_row(b, d.get("party_id"))
        owner = None
        if d.get("owner"):
            owner = _user(d.get("owner"))
            if owner is None:
                raise ValidationPlatformError("No such user.")
        contract = svc.add_contract(
            account=request.user, business=b, title=d.get("title") or "", kind=d.get("kind") or "customer", party=party,
            status=d.get("status") or "draft", starts_on=d.get("starts_on"), ends_on=d.get("ends_on"),
            value_reference=d.get("value_reference") or "", document_id=d.get("document_id"), owner=owner,
        )
        return Response(contract_public(contract), status=status.HTTP_201_CREATED)


class ContractDetailView(APIView):
    def get(self, request, business_id, contract_id):
        b, _ = _open(request, business_id, "contracts")
        return Response(contract_public(_contract_row(b, contract_id)))

    def patch(self, request, business_id, contract_id):
        b, _ = _open(request, business_id, "contracts")
        d = request.data
        changes = {k: d.get(k) for k in ("title", "kind", "status", "starts_on", "ends_on", "value_reference", "document_id", "note") if k in d}
        if "party_id" in d:
            changes["party"] = _party_row(b, d.get("party_id")) if d.get("party_id") else None
        if d.get("owner"):
            owner = _user(d.get("owner"))
            if owner is None:
                raise ValidationPlatformError("No such user.")
            changes["owner"] = owner
        contract = svc.update_contract(account=request.user, contract=_contract_row(b, contract_id), changes=changes)
        return Response(contract_public(contract))


class ProjectListCreateView(APIView):
    def get(self, request, business_id):
        b, _ = _open(request, business_id, "projects")
        return Response([project_public(p) for p in b.projects.prefetch_related("members", "milestones").select_related("lead")])

    def post(self, request, business_id):
        b, _ = _open(request, business_id, "projects")
        d = request.data
        lead = None
        if d.get("lead"):
            lead = _user(d.get("lead"))
            if lead is None:
                raise ValidationPlatformError("No such user.")
        project = svc.add_project(
            account=request.user, business=b, name=d.get("name") or "", lead=lead, status=d.get("status") or "planned",
            starts_on=d.get("starts_on"), ends_on=d.get("ends_on"), members=_accounts(d.get("members")),
            task_id=d.get("task_id") or "",
        )
        return Response(project_public(project), status=status.HTTP_201_CREATED)


class ProjectDetailView(APIView):
    def get(self, request, business_id, project_id):
        b, _ = _open(request, business_id, "projects")
        return Response(project_public(_project_row(b, project_id)))

    def patch(self, request, business_id, project_id):
        b, _ = _open(request, business_id, "projects")
        d = request.data
        changes = {k: d.get(k) for k in ("name", "status", "starts_on", "ends_on", "task_id", "note", "reason") if k in d}
        if d.get("lead"):
            lead = _user(d.get("lead"))
            if lead is None:
                raise ValidationPlatformError("No such user.")
            changes["lead"] = lead
        if "members" in d:
            changes["members"] = _accounts(d.get("members"))
        project = svc.update_project(account=request.user, project=_project_row(b, project_id), changes=changes)
        return Response(project_public(project))


class MilestoneListCreateView(APIView):
    def post(self, request, business_id, project_id):
        b, _ = _open(request, business_id, "projects")
        d = request.data
        milestone = svc.add_milestone(account=request.user, project=_project_row(b, project_id), name=d.get("name") or "",
                                      due_on=d.get("due_on"))
        return Response({"id": str(milestone.id), "name": milestone.name, "due_on": milestone.due_on, "status": milestone.status},
                        status=status.HTTP_201_CREATED)


class MilestoneDetailView(APIView):
    def patch(self, request, business_id, project_id, milestone_id):
        b, _ = _open(request, business_id, "projects")
        project = _project_row(b, project_id)
        milestone = ProjectMilestone.objects.filter(id=milestone_id, project=project).first() if svc._uuid(milestone_id) else None
        if milestone is None:
            raise NotFound("Not found.")
        milestone = svc.update_milestone(account=request.user, milestone=milestone, status=request.data.get("status") or "")
        return Response({"id": str(milestone.id), "name": milestone.name, "due_on": milestone.due_on, "status": milestone.status})
