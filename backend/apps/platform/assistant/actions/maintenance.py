"""Report a maintenance problem (Change): runs properties' own `report_maintenance` as the person. Anyone who can
see a property may report one."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from . import Action, ActionError, Field, Prepared, options, text
from apps.platform.common.text import money_text


def _properties(account, family_group) -> list:
    from apps.departments.properties.services import visible_properties

    return [p for p, acts in visible_properties(account=account, family_group=family_group) if "basic" in acts]


class ReportMaintenance(Action):
    code = "report_maintenance"
    label = "Report a maintenance problem"
    done = "Problem reported"

    def prepare(self, *, account, family_group, property="", category="", description="", priority="normal",
                estimated_cost="") -> Prepared:
        from apps.departments.properties.models import MaintenanceRequest

        description = text(description, what="description of the problem", limit=2000)
        category = (category or "").strip().lower().replace(" ", "_")
        if category not in MaintenanceRequest.Category.values:
            raise ActionError("Choose a category: " + ", ".join(MaintenanceRequest.Category.values) + ".")
        priority = (priority or "normal").lower()
        if priority not in MaintenanceRequest.Priority.values:
            raise ActionError("Choose an urgency: " + ", ".join(MaintenanceRequest.Priority.values) + ".")
        props = _properties(account, family_group)
        words = [w for w in str(property or "").lower().split() if len(w) > 2]
        if chosen := [p for p in props if str(p.id) == property]:
            props = chosen
        elif words:
            props = [p for p in props if all(w in f"{p.name} {p.city}".lower() for w in words)]
        if not props:
            raise ActionError("No property this person can see matches that.")
        if len(props) > 1:
            raise ActionError("Say which property: " + ", ".join(p.name for p in props[:8]) + ".")
        prop = props[0]
        cost = None
        if estimated_cost not in ("", None):
            try:
                cost = Decimal(str(estimated_cost))
            except InvalidOperation as exc:
                raise ActionError("The estimated cost must be an amount.") from exc
            if not cost.is_finite() or cost < 0:
                raise ActionError("The estimated cost must be an amount.")
        rows = [("Property", prop.name), ("Problem", description),
                ("Category", MaintenanceRequest.Category(category).label),
                ("Urgency", MaintenanceRequest.Priority(priority).label),
                ("Estimated cost", money_text(prop.currency, cost) if cost is not None else "Not given")]
        return Prepared(title="Report this problem?", rows=rows, values={
            "property_id": str(prop.id), "category": category, "description": description, "priority": priority,
            "estimated_cost": str(cost) if cost is not None else None})

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        from apps.departments.properties.models import MaintenanceRequest

        return [Field("property", "Property", values["property_id"], "choice", required=True,
                      options=tuple((str(p.id), p.name) for p in _properties(account, family_group))),
                Field("description", "Problem", values["description"], "long", required=True),
                Field("category", "Category", values["category"], "choice", options(MaintenanceRequest.Category.choices), required=True),
                Field("priority", "Urgency", values["priority"], "choice", options(MaintenanceRequest.Priority.choices), required=True),
                Field("estimated_cost", "Estimated cost", values["estimated_cost"] or "", "number", money=True)]

    def run(self, *, account, family_group, values) -> dict:
        from apps.departments.properties.models import Property
        from apps.departments.properties.services import report_maintenance
        from apps.platform.common.exceptions import PermissionDeniedError

        prop = Property.objects.filter(id=values["property_id"], family_group=family_group).first()
        if prop is None:
            raise PermissionDeniedError("That property is no longer available.")
        r = report_maintenance(account=account, prop=prop, category=values["category"],
                               description=values["description"], priority=values["priority"],
                               estimated_cost=values["estimated_cost"])
        return {"type": "Property", "id": str(prop.id), "label": f"{r.reference} at {prop.name}"}
