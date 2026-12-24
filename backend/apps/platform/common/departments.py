"""Canonical department register for FamilyOS."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Department:
    id: str
    name: str
    specification_status: str


DEPARTMENTS: dict[str, Department] = {
    "D01": Department("D01", "Command Centre", "approved"),
    "D02": Department("D02", "Family and Members Management", "approved"),
    "D03": Department("D03", "Relationships and Social Connections", "approved"),
    "D04": Department("D04", "Contacts Directory", "approved"),
    "D05": Department("D05", "Estate and Property Management", "approved"),
    "D06": Department("D06", "Business Management", "approved"),
    "D07": Department("D07", "Family Finance and Accounting", "approved"),
    "D08": Department("D08", "Calendar and Events", "approved"),
    "D09": Department("D09", "Tasks and Responsibilities", "approved"),
    "D10": Department("D10", "Communications and Messaging", "approved"),
    "D11": Department("D11", "Documents and Records", "approved"),
    "D12": Department("D12", "Vault and Secrets Management", "approved"),
    "D13": Department("D13", "Security and Access Management", "approved"),
    "D14": Department("D14", "Governance, Administration and Succession", "approved"),
    "D15": Department("D15", "Family Welfare and Emergency Management", "approved"),
    "D16": Department("D16", "Education and Personal Development", "approved"),
    "D17": Department("D17", "Household and Domestic Management", "approved"),
    "D18": Department("D18", "Family Application and Service Directory", "approved"),
    "D19": Department("D19", "Analytics and Reporting", "approved"),
    "D20": Department("D20", "System Administration and Technical Operations", "approved"),
}

DEPARTMENT_CHOICES = tuple((d.id, f"{d.id}, {d.name}") for d in DEPARTMENTS.values())

# Spec files historically numbered Family as Department 1 before Command Centre
# was assigned D01. Canonical IDs above are authoritative.
LEGACY_SPEC_FILE_MAPPING = {
    "Department 1": "D02",
    "Department 2": "D03",
    "Department 3": "D04",
    "Department 5": "D05",
    "Department 6": "D06",
    "Department 7": "D07",
}
