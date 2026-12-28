# D13: Security and Access Management

**Specification Version:** 1.0  
**Date:** 7 November 2026  
**Status:** Approved  
**Department:** D13  
**Project:** FamilyOS

---

## 1. Overview

D13 is responsible for the security governance, access-control policies and security operations of FamilyOS.

It provides the central framework through which users, devices, sessions, applications, departments and external participants are authenticated, authorised and monitored.

D13 must protect the confidentiality, integrity and availability of the platform while ensuring that users can access the information and functionality they are legitimately authorised to use.

It must also provide mechanisms for reviewing permissions, managing security incidents, detecting suspicious activity, responding to compromised accounts and maintaining security across the platform.

D13 is a security authority, not an unrestricted super-administrator department. Its powers must themselves be governed, restricted and auditable.

## 2. Core Objectives

D13 must:

1. Establish platform-wide security policies.
2. Manage authentication and identity verification requirements.
3. Manage registered devices and authorised sessions.
4. Govern role-based and fine-grained access control.
5. Enforce multi-family and organisational isolation.
6. Manage access requests, delegation and revocation.
7. Provide security monitoring and threat detection.
8. Manage security incidents and response procedures.
9. Support periodic access reviews.
10. Protect sensitive information and privileged operations.
11. Govern authentication methods and credential policies.
12. Support security testing, vulnerability management and compliance.
13. Provide controlled emergency security procedures.
14. Coordinate security across all departments and external integrations.

## 3. Security Architecture and Governance

D13 must establish a consistent security framework across FamilyOS.

### 3.1 Security Principles

The platform should follow:

- Least privilege.
- Default-deny access.
- Explicit authorisation.
- Separation of duties.
- Defence in depth.
- Secure-by-default configuration.
- Continuous permission validation.
- Multi-family isolation.
- Strong authentication.
- Auditable privileged actions.
- Secure failure handling.
- Minimal exposure of sensitive information.

### 3.2 Security Authority

D13 owns platform-wide security policies and security controls.

Individual departments may define additional security requirements for their own records and workflows, provided they do not weaken mandatory platform-wide security standards.

D13 must not independently change departmental ownership, grant itself access to confidential departmental content or bypass governance approval.

### 3.3 Security Policy Hierarchy

The platform should support:

1. Mandatory platform-wide security standards.
2. Family-level security policies.
3. Departmental security policies.
4. Business and organisational security policies.
5. Individual privacy and security preferences.
6. Record-specific restrictions.

Lower-level policies must not weaken mandatory higher-level protections.

Where multiple restrictions apply, the system must enforce the more restrictive applicable rule unless an authorised exception is explicitly approved.

## 4. Identity and Authentication

D13 must integrate with the identity and authentication foundations.

D02 owns family person identities and family membership records. The authentication infrastructure manages user accounts and authentication credentials, while D13 governs the security policies applied to them.

### 4.1 Authentication Requirements

The system must support:

- Password-based authentication.
- Passkeys where supported.
- Multi-factor authentication.
- Biometric device authentication through supported platform facilities.
- Recovery authentication.
- Reauthentication for sensitive operations.
- Session authentication.
- Account verification.

A password credential must be established before ordinary account sign-in is permitted.

Additional authentication methods may strengthen or supplement the required authentication process.

### 4.2 Password Security

Support:

- Secure password hashing.
- Password length requirements.
- Compromised-password checks where feasible.
- Password change.
- Password reset.
- Failed login protection.
- Rate limiting.
- Credential reuse warnings.
- Password history policies where appropriate.
- Secure recovery procedures.

Passwords must never be stored in plaintext.

Password reset must not become a mechanism for bypassing account ownership verification.

### 4.3 Multi-Factor Authentication

Support configurable MFA requirements.

Methods may include:

- Authenticator applications.
- Passkeys.
- Hardware security keys.
- Device-based authentication.
- Approved recovery methods.

MFA requirements should be stronger for administrators, vault custodians, financial approvers and other privileged users.

### 4.4 Authentication Risk

The system may evaluate:

- New device access.
- Unusual sign-in locations.
- Repeated failed attempts.
- Suspicious session behaviour.
- Unusual access patterns.
- Privilege escalation attempts.
- Unexpected recovery operations.

Risk assessments may trigger additional authentication, temporary restrictions or security review.

Automated risk decisions must be explainable and reviewable.

## 5. Device Registration and Management

The platform must maintain an authorised-device system.

### 5.1 Device Registration

Devices should have identifiable registration records containing:

- Device identifier.
- Associated user account.
- Device type.
- Operating system.
- Application information.
- Registration date.
- Last activity.
- Verification status.
- Device trust status.
- Revocation status.

Device fingerprints may assist recognition but must not be treated as sufficient proof of device identity.

### 5.2 Device Authorisation

The intended access policy is that users can access their accounts only from registered and authorised devices.

Device registration must involve an appropriate authentication and verification process.

A device must not automatically become trusted merely because it successfully submits a new device fingerprint.

Initial device enrolment, device replacement and recovery must follow explicit security policies.

### 5.3 Device Management

Users should be able to:

- View their registered devices.
- Identify active devices.
- Review device details.
- Revoke a device.
- Report a lost device.
- Review device activity.
- Request device replacement.
- Reauthorise a previously revoked device where permitted.

### 5.4 Device Limits

Support configurable limits on:

- Total registered devices.
- Active devices.
- Concurrent sessions.
- Device categories.
- Privileged-device access.

Limits may differ by account risk and organisational policy.

### 5.5 Lost or Compromised Devices

Provide immediate revocation of device authorisation and associated sessions.

The platform should support:

- Remote session termination.
- Token invalidation.
- Device trust revocation.
- Reauthentication.
- Security incident creation.
- Notifications to affected users.
- Review of recent activity.

Revocation should take effect as quickly as technically possible across all connected clients.

## 6. Session Management and Idle Security

D13 must govern authentication sessions across web and mobile applications.

### 6.1 Session Records

Sessions should track:

- User account.
- Device.
- Creation time.
- Last activity.
- Authentication method.
- Authentication strength.
- Expiry.
- Revocation status.
- Relevant security events.

### 6.2 Session Controls

Support:

- Session creation.
- Session expiry.
- Session renewal.
- Session termination.
- Concurrent-session limits.
- Remote logout.
- Session revocation.
- Suspicious-session detection.
- Reauthentication.

### 6.3 Idle Lock

The established platform requirement is:

- After 15 minutes of inactivity (the default, which a server owner can change), protected information must be concealed or the application locked.
- Access to protected information must require password reauthentication.

This is a minimum platform-wide idle protection.

More sensitive areas, particularly D12 vault access, may enforce shorter independent locking periods.

### 6.4 Application Backgrounding

The platform should support configurable protection when:

- A mobile application enters the background.
- A browser tab becomes inactive.
- A device locks.
- A user switches accounts.
- A session expires.
- A device loses authorisation.

Sensitive previews must not remain visible through application switchers or notification previews where protection is required.

### 6.5 Session Revocation

Revocation must invalidate applicable authentication tokens and prevent future access.

The system should distinguish between:

- Local logout.
- Session revocation.
- Device revocation.
- Account suspension.
- Account termination.

These actions have different security consequences.

## 7. Authorisation and Access Control

D13 must provide the shared platform authorisation framework (`apps.authz`, per ADR 0001). Role/attribute-based checks and grant-based checks (the pattern already used for D07 financial access) are both first-class, equally-supported modes of this one framework — not separate implementations. A department with an apparently distinctive access model (e.g. D12 Vault) configures this framework rather than building its own.

### 7.1 Access Control Models

Support a combination of:

- Role-based access control.
- Attribute-based access control.
- Relationship-based access control.
- Resource-level permissions.
- Context-aware access rules.
- Direct permission grants.
- Delegated permissions.

The system must not rely solely on broad roles such as administrator, manager or family member.

### 7.2 Permission Structure

Permissions should be granular enough to control:

- Department access.
- Entity access.
- Record visibility.
- Field visibility.
- Record creation.
- Record modification.
- Record deletion.
- Approval.
- Verification.
- Export.
- Sharing.
- Administration.
- Emergency access.

### 7.3 Permission Evaluation

Every protected operation must be authorised server-side.

The backend must verify:

- Authenticated identity.
- Active account status.
- Active device/session where applicable.
- Family and organisational membership.
- Applicable role assignments.
- Resource ownership.
- Delegated authority.
- Record-specific permissions.
- Relevant security restrictions.

Hiding an interface control is not an acceptable substitute for server-side access enforcement.

### 7.4 Default Deny

Access must be denied unless an applicable permission explicitly authorises it.

Missing, expired, ambiguous or invalid permissions must not result in unrestricted access.

### 7.5 Permission Changes

Permission changes must support:

- Immediate application where appropriate.
- Effective dates.
- Expiry.
- Revocation.
- Approval.
- Reason capture.
- Audit.
- Impact assessment.

The platform must prevent stale cached permissions from continuing to authorise access after revocation.

## 8. Multi-Family and Organisational Isolation

Multi-family isolation is a foundational security requirement.

### 8.1 Independent Family Groups

A person may belong to multiple family groups.

Membership in one family must not grant access to another family's records.

Every relevant request must enforce the correct family and organisational scope.

### 8.2 Isolation Requirements

The platform must prevent unauthorised cross-group access through:

- API requests.
- Search.
- Notifications.
- Reports.
- File downloads.
- Document previews.
- Exports.
- Background jobs.
- WebSocket connections.
- Cached data.
- Administrative interfaces.
- Integrations.

### 8.3 Business Isolation

Business workspaces must maintain independent security boundaries.

Family administrators must not automatically access business-confidential information.

A user's authority in one business must not grant authority in another business.

### 8.4 Testing

Cross-family and cross-business isolation must be tested continuously.

Security tests must include attempts to access resources by manipulating identifiers, API parameters, URLs, client state and background processing requests.

## 9. Role and Privilege Management

D13 must govern the security of privileged roles.

### 9.1 Role Types

Support:

- Platform security administrator.
- Family administrator.
- Department administrator.
- Business administrator.
- Security officer.
- Auditor.
- Reviewer.
- Approver.
- Custodian.
- External professional.
- Ordinary member.
- Custom roles.

These are configurable role categories, not automatic grants of unrestricted access.

### 9.2 Privileged Access

Privileged permissions should require:

- Explicit assignment.
- Appropriate approval.
- Strong authentication.
- Defined scope.
- Effective date.
- Expiry or review date.
- Audit.
- Periodic review.

### 9.3 Privilege Separation

Where possible, separate:

- Policy creation.
- Policy approval.
- Policy activation.
- Security monitoring.
- Incident investigation.
- Incident closure.
- Technical deployment.

A person must not automatically be able to approve their own privileged access request.

### 9.4 Temporary Privilege Elevation

Support temporary privilege elevation for legitimate administrative tasks.

Elevation must specify:

- Requester.
- Purpose.
- Scope.
- Duration.
- Approver.
- Authentication requirements.
- Actions performed.
- Automatic expiry.

Permanent privilege escalation must not be hidden inside a temporary elevation workflow.

## 10. Access Requests, Delegation and Revocation

D13 must provide shared mechanisms for access requests and delegated permissions.

### 10.1 Access Requests

Users may request access to:

- Departments.
- Records.
- Business workspaces.
- Shared vaults.
- Administrative functions.
- Restricted information.
- External integrations.

Requests must identify the target, purpose, scope and duration where applicable.

### 10.2 Approval

Approval authority remains with the department or entity that owns the protected resource.

D01 may provide the unified approval interface, but D13 must not take over departmental approval decisions.

### 10.3 Delegation

Support:

- Named delegates.
- Role-based delegation.
- Temporary delegation.
- Scope restrictions.
- Expiry.
- Revocation.
- Delegation history.
- Delegation review.

Delegation must not grant more authority than the granting person possesses.

### 10.4 Revocation

Revocation must be available for:

- User access.
- Device access.
- Session access.
- Role assignments.
- Direct permissions.
- Delegations.
- External integrations.
- API credentials.
- Privileged access.

Where immediate revocation is technically impossible, the system must apply documented mitigation and communicate the remaining exposure.

## 11. Access Reviews and Certification

D13 must support periodic reviews of access rights.

### 11.1 Review Scope

Reviews may cover:

- User accounts.
- Registered devices.
- Active sessions.
- Role assignments.
- Direct permission grants.
- Business workspace access.
- Department access.
- External professionals.
- Delegations.
- Vault custodians.
- Service accounts.
- API credentials.

### 11.2 Review Actions

Reviewers should be able to:

- Confirm access.
- Modify permissions.
- Revoke access.
- Request clarification.
- Escalate concerns.
- Mark an access arrangement for further review.

### 11.3 Review Scheduling

Support:

- Scheduled reviews.
- Event-triggered reviews.
- High-risk access reviews.
- Expiry-based reviews.
- Ownership-change reviews.
- Staff departure reviews.
- Succession-related reviews.

### 11.4 Review Evidence

Maintain:

- Reviewer.
- Review date.
- Scope.
- Decision.
- Reason.
- Changes made.
- Outstanding issues.
- Completion status.

Failure to complete a review must not silently imply approval.

## 12. Security Monitoring and Threat Detection

D13 must provide central security monitoring.

### 12.1 Monitoring Events

Monitor security-relevant events such as:

- Failed logins.
- Successful authentication.
- New device registration.
- Device revocation.
- Session creation.
- Session termination.
- Password changes.
- MFA changes.
- Permission changes.
- Privilege escalation.
- Suspicious exports.
- Repeated access denials.
- Unusual authentication patterns.
- API credential usage.
- Security policy changes.
- Emergency access.
- Account recovery.
- External integration changes.

### 12.2 Detection Capabilities

Support rule-based detection and, where justified, behavioural anomaly detection.

Potential detections:

- Brute-force attempts.
- Credential stuffing.
- Unusual device access.
- Suspicious account recovery.
- Unusual data access.
- Privilege abuse.
- Unusual export volume.
- Unexpected access to restricted records.
- Cross-family access attempts.
- Compromised credentials.
- Unusual API activity.

Automated detection must not be treated as conclusive proof of malicious conduct.

### 12.3 Alert Severity

Support configurable severity levels:

- Informational.
- Low.
- Medium.
- High.
- Critical.

Alerts should identify the affected account, device, resource or policy without unnecessarily exposing sensitive content.

### 12.4 Monitoring Privacy

Security monitoring must not become general surveillance of family members.

D13 may process security metadata needed to protect the platform, but it must not silently monitor private conversations, personal communications or unrelated user behaviour.

## 13. Security Incident Management

D13 must provide a structured security incident management system.

### 13.1 Incident Types

- Account compromise.
- Lost or stolen device.
- Credential exposure.
- Unauthorised access.
- Data disclosure.
- Malware.
- Suspicious activity.
- Privilege abuse.
- Integration compromise.
- API credential leakage.
- Encryption or key-management incident.
- Data integrity incident.
- Availability attack.
- Suspected cross-family exposure.

### 13.2 Incident Lifecycle

Suggested states:

- Reported.
- Under assessment.
- Confirmed.
- Contained.
- Under investigation.
- Remediation in progress.
- Recovery in progress.
- Resolved.
- Closed.
- Reopened.

### 13.3 Response Actions

Depending on severity and authority:

- Revoke sessions.
- Disable devices.
- Suspend accounts.
- Rotate credentials.
- Revoke API keys.
- Restrict integrations.
- Preserve evidence.
- Isolate affected services.
- Notify affected users.
- Initiate recovery.
- Escalate to relevant authorities or professionals where required.

### 13.4 Incident Coordination

D13 coordinates security response.

Other departments remain responsible for their own operational and legal records.

For example, a property security incident may require D05 involvement, while a welfare emergency may require D15.

### 13.5 Post-Incident Review

Every significant incident should support:

- Root-cause analysis.
- Impact assessment.
- Affected records and users.
- Containment history.
- Remediation.
- Lessons learned.
- Security policy changes.
- Follow-up tasks.
- Verification of corrective action.

Security incidents must not be silently deleted or rewritten.

## 14. Vulnerability and Security Testing Management

D13 must govern security testing across the platform.

### 14.1 Testing Categories

- Authentication testing.
- Authorisation testing.
- API security testing.
- Web application testing.
- Mobile application testing.
- Database security testing.
- File upload testing.
- Session management testing.
- Encryption review.
- Dependency vulnerability scanning.
- Infrastructure testing.
- Multi-family isolation testing.
- Backup and recovery security testing.

### 14.2 Vulnerability Records

Maintain:

- Vulnerability identifier.
- Affected component.
- Severity.
- Discovery source.
- Evidence.
- Impact.
- Exploitability.
- Assigned owner.
- Remediation plan.
- Target date.
- Verification result.
- Closure status.

### 14.3 Security Testing Environments

Support separate development, testing and production security configurations.

Testing must use synthetic or appropriately protected data.

Security tests must not unnecessarily expose real family information.

### 14.4 Independent Review

Critical security components should receive independent review where feasible.

This is particularly important for:

- Authentication.
- Authorisation.
- Device trust.
- Multi-family isolation.
- D12 encryption and recovery.
- File access.
- Financial permissions.
- Emergency access.
- Privileged administration.

## 15. Application and API Security

D13 must establish security requirements for all application interfaces.

### 15.1 API Security

Requirements include:

- Authentication.
- Server-side authorisation.
- Input validation.
- Output filtering.
- Rate limiting.
- Request size limits.
- Secure error handling.
- Token validation.
- API versioning.
- Abuse prevention.
- Audit of sensitive operations.

### 15.2 Web Security

Support appropriate protections against:

- Cross-site scripting.
- Cross-site request forgery.
- Injection.
- Session theft.
- Clickjacking.
- Insecure direct object references.
- Open redirects.
- Unauthorised data exposure.
- Malicious file uploads.

### 15.3 Mobile Security

Support:

- Secure token storage.
- Protected local data.
- Secure device registration.
- Application integrity checks where appropriate.
- Sensitive-screen protection.
- Secure deep links.
- Session revocation.
- Controlled offline storage.

### 15.4 Integration Security

External integrations must use:

- Scoped credentials.
- Explicit authorisation.
- Secure secret storage.
- Expiry and rotation.
- Revocation.
- Provider validation.
- Audit.
- Minimal data disclosure.

## 16. Encryption and Data Protection Governance

D13 owns platform-wide encryption requirements and standards.

### 16.1 Data Classification

Define data sensitivity categories and minimum protection requirements.

Departments may add stricter classifications for their own information.

### 16.2 Encryption Requirements

Govern:

- Transport encryption.
- Database encryption.
- File encryption.
- Backup encryption.
- Application-level encryption.
- Secret encryption.
- Key management.
- Key rotation.
- Key revocation.
- Secure deletion.

### 16.3 Cryptographic Governance

Support:

- Approved algorithms.
- Approved libraries.
- Key lifecycle policies.
- Cryptographic configuration reviews.
- Certificate management.
- Algorithm deprecation.
- Key compromise response.

D12 retains ownership of vault secret records and its specialised secret protection implementation, while D13 governs mandatory platform security standards.

### 16.4 Privacy and Data Minimisation

Security controls must support:

- Least-data collection.
- Purpose limitation.
- Restricted disclosure.
- Retention controls.
- Secure deletion.
- Consent where applicable.
- Privacy-preserving analytics.

## 17. External Users and Professionals

D13 must govern security requirements for external accounts.

External users include:

- Contractors.
- Tenants.
- Employees.
- Accountants.
- Lawyers.
- Auditors.
- Consultants.
- Service providers.
- Other approved participants.

Requirements:

- Explicit invitation.
- Identity verification appropriate to risk.
- Scoped permissions.
- Expiry.
- Session controls.
- Device policies where appropriate.
- Revocation.
- Access review.
- Activity history.

External access must not automatically create family membership or grant access to the internal family application.

## 18. Emergency Security Access

D13 must provide security controls for emergency access across the platform, implemented as the platform's shared `EmergencyAccessGrant` primitive (see `specs/platform-delegated-authority-and-emergency-access.md`), which D12 and D15 scope to their own resources rather than each building a separate break-glass workflow.

Support:

- Break-glass access.
- Emergency session revocation.
- Emergency account recovery.
- Emergency credential rotation.
- Temporary security privilege elevation.
- Emergency evidence preservation.
- Retrospective review.
- Emergency notifications.

Emergency access must be restricted to the actual emergency scope.

D13 must not use emergency security authority to bypass D12's protected secret recovery arrangements, D14 governance or departmental ownership rules without a legitimate and documented basis.

## 19. Security Policies and Compliance

D13 must support configurable security policies.

Examples include:

- Password requirements.
- MFA requirements.
- Device registration policies.
- Session duration.
- Idle locking.
- External access.
- Privileged access.
- Data classification.
- Encryption requirements.
- API credential management.
- Incident response.
- Retention-related security.
- Security review schedules.

### 19.1 Policy Lifecycle

Policies should support:

- Draft.
- Under review.
- Approved.
- Active.
- Superseded.
- Retired.

Policy changes must be versioned and auditable.

### 19.2 Jurisdictional Compliance

The platform should support configurable compliance requirements for the jurisdictions in which family members and organisations operate.

Applicable requirements must be reviewed with qualified professionals.

The system must not assume that one country's rules automatically apply to all family activities or international businesses.

## 20. Security Dashboards and Reporting

D13 should provide security dashboards for authorised security personnel.

Possible indicators:

- Active accounts.
- Registered devices.
- Active sessions.
- Failed login attempts.
- MFA adoption.
- Expiring privileged access.
- Outstanding access reviews.
- Security alerts.
- Open incidents.
- Vulnerability backlog.
- Unreviewed high-risk events.
- External account access.
- Integration credential status.
- Security policy compliance.

### 20.1 Privacy Restrictions

Security dashboards must expose only information required for the viewer's authorised responsibilities.

They must not become a mechanism for browsing private messages, personal financial records, vault contents or unrelated departmental data.

D19 owns consolidated cross-department analytics.

## 21. Administration and Configuration

D13 must support authorised configuration of:

- Authentication policies.
- Password policies.
- MFA policies.
- Device policies.
- Session policies.
- Role and permission standards.
- Access review schedules.
- Security alert rules.
- Incident severity levels.
- Vulnerability classifications.
- Encryption standards.
- External access policies.
- Security integration settings.
- Emergency procedures.

### 21.1 Configuration Safeguards

Security configuration changes must support:

- Authorised change requests.
- Risk assessment.
- Approval where required.
- Version history.
- Testing.
- Rollback.
- Audit.
- Impact assessment.

A single administrator must not be able to weaken critical platform security protections without the required independent approval.

## 22. Integration with Other Departments

| Department | Integration |
|---|---|
| D01 Command Centre | Security alerts, authorised approval workflows and security status summaries |
| D02 Family and Members | Identity, account status and membership references |
| D03 Relationships | Authorised representative and delegation references |
| D04 Contacts | Verified contact channels for security notifications |
| D05 Estate and Property | Property access and security-related permissions |
| D06 Business Management | Business workspace security and privileged access |
| D07 Family Finance | Strong authentication and sensitive financial permissions |
| D08 Calendar and Events | Security review and credential-expiry scheduling |
| D09 Tasks and Responsibilities | Security remediation and access-review tasks |
| D10 Communications | Secure messaging controls and account security |
| D11 Documents and Records | Document access, file protection and security evidence |
| D12 Vault and Secrets | Encryption standards, authentication and secret access security |
| D14 Governance and Succession | Security policy authority and privileged succession controls |
| D15 Welfare and Emergency | Emergency access and incident coordination |
| D16 Education and Development | Education record access policies |
| D17 Household Management | Household access and external staff permissions |
| D18 Application and Service Directory | External service and integration security |
| D19 Analytics and Reporting | Controlled security reporting |
| D20 Technical Operations | Infrastructure security, monitoring, deployment and recovery |

## 23. Non-Functional Requirements

D13 must provide:

- Strong authentication.
- Fine-grained authorisation.
- Reliable permission enforcement.
- Multi-family isolation.
- Secure device management.
- Effective session revocation.
- Tamper-evident security history.
- High availability for critical security services.
- Scalable monitoring.
- Reliable alert delivery.
- Secure failure handling.
- Documented APIs.
- Automated security testing.
- Recovery and resilience.
- Independent security review.

Security controls must fail closed where access decisions cannot be safely established.

## 24. Core Business Rules

1. Every protected operation requires server-side authorisation.
2. Default access is denied unless explicitly granted.
3. Family membership does not imply unrestricted departmental access.
4. Device fingerprints alone do not establish device trust.
5. New devices require an explicit verification and authorisation process.
6. The platform-wide idle protection asks for the password, or the phone's own lock, after 15 minutes of inactivity by default.
7. More sensitive areas may enforce shorter locking periods.
8. Revoked sessions and devices must lose access.
9. Delegated authority cannot exceed the authority of the delegator.
10. Privileged access must be scoped and auditable.
11. Self-approval of privileged access is prohibited.
12. Family administrators are not automatically security super-administrators.
13. Security monitoring must not become unrestricted personal surveillance.
14. Automated risk detection is not conclusive proof of wrongdoing.
15. Emergency access must be justified, scoped and reviewed.
16. Security logs must not expose secret values or unnecessary sensitive content.
17. Departmental owners retain authority over their records and business processes.
18. External users receive only explicitly granted permissions.
19. Permission revocation must invalidate stale authorisation state.
20. Critical security policy changes require appropriate independent approval.
21. Cross-family isolation must apply to every application layer and background process.
22. Security exceptions must be documented, limited and reviewable.

## 25. Acceptance Criteria

D13 will be considered functionally implemented and verified when:

- Authentication policies are centrally governed.
- Password and MFA controls operate correctly.
- Device registration requires appropriate verification.
- Device revocation invalidates associated access.
- Session management and remote logout work correctly.
- The idle protection is enforced.
- Sensitive areas can enforce shorter locks.
- Server-side authorisation is consistently enforced.
- Role, attribute, relationship and resource permissions operate correctly.
- Multi-family isolation passes comprehensive tests.
- Business workspace isolation is verified.
- Privileged access requires appropriate controls.
- Access requests, delegation and revocation are auditable.
- Periodic access reviews operate correctly.
- Security monitoring identifies configured threat patterns.
- Incident workflows support containment and recovery.
- Vulnerability management is operational.
- External access is scoped and revocable.
- Emergency security procedures are tested.
- Security dashboards respect information boundaries.
- Critical security policies cannot be silently weakened.
- Backup and recovery security controls are verified.
- Independent security review finds no unresolved critical vulnerabilities.

## 26. Recommended Implementation Phases

**Phase 1: Security Policy Foundation**
- Threat model.
- Security architecture.
- Authentication standards.
- Authorisation standards.
- Multi-family isolation.
- Data classification.
- Security governance.

**Phase 2: Authentication and Device Security**
- Password security.
- MFA.
- Device registration.
- Device verification.
- Session management.
- Idle locking.
- Revocation.

**Phase 3: Authorisation and Privileged Access**
- Role-based permissions.
- Attribute and relationship policies.
- Resource-level permissions.
- Delegation.
- Access requests.
- Privileged access controls.

**Phase 4: Monitoring and Audit**
- Security event collection.
- Security alerts.
- Monitoring dashboards.
- Access reviews.
- Suspicious activity detection.

**Phase 5: Incident Response**
- Incident records.
- Account compromise workflows.
- Device loss procedures.
- Credential revocation.
- Emergency access.
- Recovery and post-incident reviews.

**Phase 6: Advanced Security**
- Vulnerability management.
- Cryptographic governance.
- External security integrations.
- Advanced threat detection.
- Compliance policies.
- Independent security assessments.

Security architecture and access enforcement must be established before implementing high-risk departmental capabilities.

## 27. Final Specification Position

D13 is a foundational security department that protects the entire FamilyOS ecosystem.

Its responsibility is to ensure that every user, device, session, department, business, integration and privileged operation follows clearly defined security and access rules.

It must provide strong security without creating unrestricted administrative surveillance or allowing security administrators to bypass the authority of other departments.
