"""The permission catalogue: every code the services check, so each can be put in a role and granted from the
console.

Plain data, no model imports: the data migration reads it too. A new code a service checks belongs here.
"""

# (code, name, department)
PERMISSIONS = [
    ("d01.command.use", "Use command palette", "D01"),
    ("d01.approvals.act", "Act on approvals", "D01"),
    ("d02.members.view", "View family members", "D02"),
    ("d02.members.manage", "Manage family members", "D02"),
    ("d02.genealogy.verify", "Verify genealogy", "D02"),
    ("d02.archive.manage", "Manage the family archive", "D02"),
    ("d03.family.manage", "Manage family relationships", "D03"),
    ("d03.responsibilities.authorise", "Authorise responsibilities", "D03"),
    ("d03.handover.release", "Release a handover", "D03"),
    ("d04.contacts.manage", "Manage family contacts", "D04"),
    ("d04.contacts.view_sensitive", "View sensitive contact fields", "D04"),
    ("d04.identities.review", "Review contact identities", "D04"),
    ("d05.properties.view", "View properties", "D05"),
    ("d05.property.administer", "Administer properties", "D05"),
    ("d05.property.verify", "Verify property records", "D05"),
    ("d06.business.administer", "Administer businesses", "D06"),
    ("d06.business.verify", "Verify business records", "D06"),
    ("d07.entities.create", "Create collective financial entities", "D07"),
    ("d08.calendars.manage_collective", "Manage collective calendars", "D08"),
    ("d08.events.publish", "Publish official events", "D08"),
    ("d09.tasks.view_collective", "View collective tasks", "D09"),
    ("d09.tasks.manage_collective", "Manage collective tasks", "D09"),
    ("d10.moderation.review", "Review messages", "D10"),
    ("d11.documents.view_collective", "View collective documents", "D11"),
    ("d11.documents.manage_collective", "Manage collective documents", "D11"),
    ("d11.records.manage", "Manage records", "D11"),
    ("d13.applications.block", "Block applications", "D13"),
    ("d13.delegations.approve", "Approve delegations", "D13"),
    ("d13.recovery.assist", "Assist account recovery", "D13"),
    ("d14.governance.administer", "Administer governance", "D14"),
    ("d14.instruments.approve", "Approve instruments", "D14"),
    ("d15.welfare.officer", "Act as a welfare officer", "D15"),
    ("d15.welfare.approve", "Approve welfare", "D15"),
    ("d15.welfare.administer", "Administer welfare", "D15"),
    ("d15.emergency.respond", "Respond to emergencies", "D15"),
    ("d16.records.verify", "Verify education records", "D16"),
    ("d16.institutions.manage", "Manage institutions", "D16"),
    ("d16.programmes.manage", "Manage programmes", "D16"),
    ("d17.households.administer", "Administer households", "D17"),
    ("d18.directory.administer", "Administer the directory", "D18"),
    ("d18.catalogue.approve", "Approve catalogue listings", "D18"),
    ("d18.providers.verify", "Verify service providers", "D18"),
    ("d19.analytics.administer", "Administer analytics sources", "D19"),
]

# Sensitive powers nobody held before the console could grant roles. They are in the
# catalogue but in no role by default: the console grants them to named members.
SENSITIVE_PERMISSIONS = [
    ("d11.legal_hold.manage", "Place and release legal holds", "D11"),
    ("d11.records.dispose", "Request and approve record disposal", "D11"),
    ("d13.emergency_access.request", "Request emergency access", "D13"),
    ("d13.emergency_access.review", "Review emergency access", "D13"),
    ("d15.safeguarding.manage", "Manage safeguarding cases", "D15"),
    ("d16.assistance.coordinate", "Arrange educational support", "D16"),
]

CATALOGUE = PERMISSIONS + SENSITIVE_PERMISSIONS
SENSITIVE_CODES = frozenset(code for code, _, _ in SENSITIVE_PERMISSIONS)
