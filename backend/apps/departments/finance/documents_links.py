"""Documents on finance records: investments, funds and books, money requests, loans and expense
claims. D07 decides who may add and see; D11 keeps them.

Personal books stay private: only the book's owner (or someone acting for them) adds documents to
one, and those documents are the owner's personal documents, which a link never opens to anyone.
Family funds' documents belong to the family; whoever may see the record's amounts sees them.
Under-18s never see a family fund's documents; those in their own book are theirs."""

import uuid

from apps.departments.documents.links import Attachable, Kind, register_attachable
from apps.departments.documents.models import Document
from apps.platform.common.exceptions import PermissionDeniedError

from .models import ExpenseClaim, FinancialEntity, Investment, Loan, PaymentRequest
from .models_submissions import MoneySubmission


def _uuid(value) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def _access(account, entity):
    from .services import access_of

    return access_of(account, entity)


def _sees_book(account, entity) -> bool:
    a = _access(account, entity)
    return bool(a.view and not a.minor)


def _manages(account, entity) -> bool:
    a = _access(account, entity)
    return bool(a.manage and not a.via_emergency and not a.minor)


def _child(account) -> bool:
    """Under 18 (by date of birth): never sees or adds a family fund's documents, however involved."""
    from .services import is_child

    return is_child(account)


def _involved(account, *account_ids) -> bool:
    return not _child(account) and account.id in {i for i in account_ids if i}


def _existing_ok(account, record, document, entity) -> bool:
    """On a personal book only the owner's own personal documents may be attached: attaching a family
    document there would open it to whoever the owner shares the book with."""
    if entity.owner_person_id:
        return document.owner_type == Document.OwnerType.PERSONAL and document.owner_person_id == entity.owner_person_id
    return True


def _personal_owner(account, entity) -> bool:
    """The book's owner, or whoever looks after a child's money for them."""
    if not entity.owner_person_id:
        return False
    return entity.owner_person_id == account.person_id or _access(account, entity).guardian


def _owner_for(entity, account):
    """A personal book's documents are its owner's own; a family fund's belong to the family."""
    if entity.owner_person_id:
        if not _personal_owner(account, entity):
            raise PermissionDeniedError("Only the book's owner adds documents to a personal book.")
        return Document.OwnerType.PERSONAL, entity.owner_person, ""
    return Document.OwnerType.FAMILY, None, ""


def _adds(account, entity, *involved_account_ids) -> bool:
    if entity.owner_person_id:
        return _personal_owner(account, entity)
    return _manages(account, entity) or _involved(account, *involved_account_ids)


def _seeing(model, related_entity, check):
    def can_see(*, account, family_group, record_ids):
        ids = [i for i in record_ids if _uuid(i)]
        rows = model.objects.filter(id__in=ids, **{f"{related_entity}__family_group": family_group}) if related_entity else \
            model.objects.filter(id__in=ids, family_group=family_group)
        if related_entity:
            rows = rows.select_related(related_entity)
        return [str(r.id) for r in rows if check(account, r)]
    return can_see


def _loader(model, related_entity):
    def load(family_group, record_id):
        if not _uuid(record_id):
            return None
        filters = {f"{related_entity}__family_group": family_group, f"{related_entity}__is_archived": False} if related_entity else \
            {"family_group": family_group, "is_archived": False}
        qs = model.objects.filter(id=record_id, **filters)
        return (qs.select_related(related_entity) if related_entity else qs).first()
    return load


def _all(model, related_entity):
    def all_ids(family_group):
        filters = {f"{related_entity}__family_group": family_group, f"{related_entity}__is_archived": False} if related_entity else \
            {"family_group": family_group, "is_archived": False}
        return [str(i) for i in model.objects.filter(**filters).values_list("id", flat=True)]
    return all_ids


# ---- investments -----------------------------------------------------------------------------------


def _inv_sees(account, inv) -> bool:
    from .investments import rights

    r = rights(account, inv)
    return bool(r["see"] and r["amounts"])


def _inv_adds(account, inv) -> bool:
    from .investments import is_investor, rights

    if inv.entity.owner_person_id:
        return _personal_owner(account, inv.entity)
    return bool(rights(account, inv)["manage"] or (is_investor(account, inv) and _inv_sees(account, inv)))


register_attachable(Attachable(
    record_type="Investment",
    area="Finance",
    kinds=[
        Kind("proof_of_purchase", "Proof of purchase or payment", "finance-accounting"),
        Kind("certificate", "Certificate or contract", "contracts-agreements"),
        Kind("statement", "Statement", "finance-accounting"),
        Kind("contract_note", "Contract note", "finance-accounting"),
        Kind("maturity_or_sale", "Maturity, sale or withdrawal", "finance-accounting"),
        Kind("receipt", "Receipt", "finance-accounting"),
        Kind("photo", "Photo", "photographs-media"),
        Kind("other", "Other", "other"),
    ],
    load=_loader(Investment, "entity"),
    label=lambda inv: inv.name,
    owner=lambda inv: (Document.OwnerType.FAMILY, None, ""),
    owner_for=lambda inv, account: _owner_for(inv.entity, account),
    can_add=_inv_adds,
    can_see=_seeing(Investment, "entity", _inv_sees),
    can_attach_existing=lambda account, inv, doc: _existing_ok(account, inv, doc, inv.entity),
    can_remove=lambda account, inv: _personal_owner(account, inv.entity) if inv.entity.owner_person_id else _manages(account, inv.entity),
    all_ids=_all(Investment, "entity"),
))


# ---- funds and books ---------------------------------------------------------------------------------

register_attachable(Attachable(
    record_type="FinancialEntity",
    area="Finance",
    kinds=[
        Kind("rules", "Fund rules or constitution", "governance-administration"),
        Kind("bank_statement", "Bank statement", "finance-accounting"),
        Kind("minutes", "Minutes", "meetings-minutes"),
        Kind("agreement", "Agreement", "contracts-agreements"),
        Kind("receipt", "Receipt", "finance-accounting"),
        Kind("other", "Other", "other"),
    ],
    load=_loader(FinancialEntity, None),
    label=lambda e: e.name,
    owner=lambda e: (Document.OwnerType.FAMILY, None, ""),
    owner_for=_owner_for,
    can_add=lambda account, e: _adds(account, e),
    can_see=_seeing(FinancialEntity, None, _sees_book),
    can_attach_existing=lambda account, e, doc: _existing_ok(account, e, doc, e),
    all_ids=_all(FinancialEntity, None),
))


# ---- money requests, loans, expense claims -----------------------------------------------------------

register_attachable(Attachable(
    record_type="PaymentRequest",
    area="Finance",
    kinds=[
        Kind("invoice", "Invoice or quote", "finance-accounting"),
        Kind("receipt", "Receipt", "finance-accounting"),
        Kind("proof_of_payment", "Proof of payment", "finance-accounting"),
        Kind("other", "Other", "other"),
    ],
    load=_loader(PaymentRequest, "entity"),
    label=lambda r: f"{r.reference}: {r.description}",
    owner=lambda r: (Document.OwnerType.FAMILY, None, ""),
    owner_for=lambda r, account: _owner_for(r.entity, account),
    can_add=lambda account, r: _adds(account, r.entity, r.requester_id),
    can_see=_seeing(PaymentRequest, "entity", lambda account, r: _sees_book(account, r.entity) or _involved(account, r.requester_id)),
    can_attach_existing=lambda account, r, doc: _existing_ok(account, r, doc, r.entity),
    can_remove=lambda account, r: _personal_owner(account, r.entity) if r.entity.owner_person_id else _manages(account, r.entity),
))

register_attachable(Attachable(
    record_type="Loan",
    area="Finance",
    kinds=[
        Kind("agreement", "Loan agreement", "contracts-agreements"),
        Kind("repayment_proof", "Repayment proof", "finance-accounting"),
        Kind("other", "Other", "other"),
    ],
    load=_loader(Loan, "entity"),
    label=lambda loan: f"{loan.reference}: {loan.counterparty}",
    owner=lambda loan: (Document.OwnerType.FAMILY, None, ""),
    owner_for=lambda loan, account: _owner_for(loan.entity, account),
    can_add=lambda account, loan: _adds(account, loan.entity) or (
        not loan.entity.owner_person_id and not _child(account) and loan.counterparty_person_id == account.person_id),
    can_see=_seeing(Loan, "entity", lambda account, loan: _sees_book(account, loan.entity) or (
        not _child(account) and loan.counterparty_person_id is not None and loan.counterparty_person_id == account.person_id)),
    can_attach_existing=lambda account, loan, doc: _existing_ok(account, loan, doc, loan.entity),
    can_remove=lambda account, loan: _personal_owner(account, loan.entity) if loan.entity.owner_person_id else _manages(account, loan.entity),
))

register_attachable(Attachable(
    record_type="ExpenseClaim",
    area="Finance",
    kinds=[
        Kind("receipt", "Receipt", "finance-accounting"),
        Kind("invoice", "Invoice", "finance-accounting"),
        Kind("other", "Other", "other"),
    ],
    load=_loader(ExpenseClaim, "entity"),
    label=lambda c: f"{c.reference}: {c.description}",
    owner=lambda c: (Document.OwnerType.FAMILY, None, ""),
    owner_for=lambda c, account: _owner_for(c.entity, account),
    can_add=lambda account, c: _adds(account, c.entity, c.claimant_id),
    can_see=_seeing(ExpenseClaim, "entity", lambda account, c: _involved(account, c.claimant_id) or (
        not _child(account) and (_access(account, c.entity).approve or _manages(account, c.entity)))),
    can_attach_existing=lambda account, c, doc: _existing_ok(account, c, doc, c.entity),
    can_remove=lambda account, c: _personal_owner(account, c.entity) if c.entity.owner_person_id else _manages(account, c.entity),
))


def _sent_sees(account, sub) -> bool:
    """The sender, and whoever could confirm it: never anyone else, so nobody learns of the book through it."""
    from .submissions import _is_sender, may_answer

    return not _child(account) and (_is_sender(account, sub) or may_answer(account, sub))


register_attachable(Attachable(
    record_type="MoneySubmission",
    area="Finance",
    kinds=[
        Kind("receipt", "Receipt", "finance-accounting"),
        Kind("invoice", "Invoice", "finance-accounting"),
        Kind("other", "Other", "other"),
    ],
    load=_loader(MoneySubmission, "entity"),
    label=lambda s: f"Money sent to be recorded: {s.description}",
    owner=lambda s: (Document.OwnerType.FAMILY, None, ""),
    owner_for=lambda s, account: _owner_for(s.entity, account),
    can_add=lambda account, s: _adds(account, s.entity, s.sender_id),
    can_see=_seeing(MoneySubmission, "entity", _sent_sees),
    can_attach_existing=lambda account, s, doc: _existing_ok(account, s, doc, s.entity),
    can_remove=lambda account, s: _personal_owner(account, s.entity) if s.entity.owner_person_id else _manages(account, s.entity),
))
