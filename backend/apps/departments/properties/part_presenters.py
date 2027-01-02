"""A property as someone with access to some parts of it sees it: those parts and what goes on in them, nothing about the rest."""

from __future__ import annotations

from . import part_access as pa
from .parts import part_dict


def part_detail(p, account) -> dict:
    from .presenters import _name, inspection_dict, maintenance_dict, tenancy_dict

    rights = pa.part_rights(account, p)
    ids = list(rights)
    letting = [i for i, a in rights.items() if "tenants" in a]
    M = p.maintenance.select_related("reported_by", "manager", "component", "approved_by", "contractor_account", "verified_by")
    works = {i for i, a in rights.items() if "maintenance" in a}
    checking = [i for i, a in rights.items() if "inspections" in a]
    return {
        "parts_only": True, "currency": p.currency,
        "components": [part_dict(c) for c in p.components.filter(is_archived=False, id__in=ids)],
        "maintenance": [maintenance_dict(r, {"basic"} | rights.get(str(r.component_id), set()), account) for r in M
                        if str(r.component_id) in works or r.reported_by_id == account.id],
        "inspections": [inspection_dict(i, account) for i in p.inspections.filter(component_id__in=checking).select_related("contractor", "completed_by", "created_by")],
        "occupancies": [{"id": str(o.id), "category": o.category, "category_label": o.get_category_display(),
                         "occupant": _name(o.occupant_person) or o.occupant_name, "component_id": str(o.component_id),
                         "component": o.component.name, "starts_on": o.starts_on, "ends_on": o.ends_on}
                        for o in p.occupancies.filter(component_id__in=letting).select_related("component", "occupant_person")],
        "tenancies": [tenancy_dict(t, account, {"basic", "tenants"}) for t in p.tenancies.filter(component_id__in=letting).select_related("component")],
    }
