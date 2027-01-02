"""Everything about a property, in modules: access, registration, interests, tenancy, maintenance, inspections, records, livestock and
rent_requests. This file only gathers them, so `services.<name>` keeps working everywhere.
"""

from __future__ import annotations

import calendar  # noqa: F401
import datetime  # noqa: F401
import re  # noqa: F401
from apps.departments.businesses import reviewing  # noqa: F401
from apps.departments.businesses.privacy import owner_authority  # noqa: F401
from apps.platform.activity.services import publish_activity_event  # noqa: F401
from apps.platform.audit.services import record_audit  # noqa: F401
from apps.platform.authz.record_visibility import can_view_record  # noqa: F401
from apps.platform.authz.services import has_active_membership, has_permission  # noqa: F401
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError  # noqa: F401
from apps.platform.common.home import home_currency  # noqa: F401
from apps.platform.common.text import money_text  # noqa: F401
from apps.platform.identity.models import UserAccount  # noqa: F401
from decimal import Decimal, InvalidOperation  # noqa: F401
from django.db import transaction  # noqa: F401
from django.db.models import Q, Sum  # noqa: F401
from django.utils import timezone  # noqa: F401
from . import privacy as pv  # noqa: F401
from .models import (
    Contractor,
    ContractorEngagement,
    Encumbrance,
    FarmUnit,
    Inspection,
    InsurancePolicy,
    LivestockGroup,
    LivestockMovement,
    MaintenanceRequest,
    MaintenanceSchedule,
    MeterReading,
    Occupancy,
    Property,
    PropertyAccessGrant,
    PropertyComponent,
    PropertyDocumentLink,
    PropertyEvent,
    PropertyInterest,
    RentCharge,
    RentPayment,
    Tenancy,
    UtilityAccount,
    Valuation,
)  # noqa: F401
from .access import (  # noqa: F401
    ACTIONS,
    ALL,
    M,
    MONEY_TOO_BIG,
    P,
    PERM_ADMIN,
    PERM_VERIFY,
    R,
    REVIEW_CODES,
    SPLIT_WINDOW_DAYS,
    _CREDENTIAL,
    _business_manager,
    _date,
    _event,
    _granted,
    _hist,
    _may_review,
    _money,
    _no_credentials,
    _notify,
    _operates_part,
    _ops,
    _owners,
    _perm,
    _private_actions,
    _private_rights,
    _review_parties,
    _uuid,
    _who,
    _whole,
    _with_action,
    actions_for,
    actions_on,
    active_grants,
    decides_alone,
    get_property,
    is_caretaker,
    owner_alone,
    read_property,
    require,
    visible_properties,
)
from .registration import (  # noqa: F401
    DETAIL_FIELDS,
    TERMINAL,
    _component,
    _may_review_list,
    _not_frozen,
    add_component,
    find_duplicates,
    propose_property,
    resubmit,
    review_registration,
    set_status,
    update_property,
)
from .interests import (  # noqa: F401
    _may_verify,
    grant_access,
    record_encumbrance,
    record_interest,
    review_encumbrance,
    revoke_access,
    total_verified_share,
    verify_interest,
)
from .inspections import (  # noqa: F401
    _manages_work,
    engage_contractor,
    progress_inspection,
    register_contractor,
    schedule_inspection,
    set_contractor_status,
    visible_contractors,
)
from .records import (  # noqa: F401
    add_utility,
    record_policy,
    record_reading,
    record_valuation,
    remind_insurance,
)
from .livestock import (  # noqa: F401
    FARM_TYPES,
    _DECREASE,
    _INCREASE,
    _approved,
    _farm,
    add_farm_unit,
    add_livestock,
    record_movement,
)
from .rent_requests import (  # noqa: F401
    request_rent_payment,
    sync_rent_payment,
)
from .tenancy import (  # noqa: F401
    _add_months,
    add_occupancy,
    change_tenancy,
    create_tenancy,
    due_dates,
    end_occupancy,
    generate_charges,
    link_document,
    record_payment,
    statement,
    verify_payment,
    waive_charge,
)
from .maintenance import (  # noqa: F401
    _cost_when_done,
    _make_task,
    _mref,
    _needs_owner,
    _operator_agreement,
    _tell_reporter,
    _window_total,
    add_schedule,
    approve_maintenance,
    emergency_start,
    plan_maintenance,
    progress_maintenance,
    property_daily,
    report_maintenance,
    report_maintenance_for_household,
    reporter_not_fixed,
    review_emergency,
    within_approval,
)
