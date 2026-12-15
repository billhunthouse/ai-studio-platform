# Requirement Management — ADDED Requirements

状态：JEV技术复评APPROVE（2026-12-12），不代替业务审批或原服务重启授权。

## ADDED Requirements

### Requirement: Return from requirement detail with context
Requirement detail SHALL always provide a visible return action. A validated same-project entry from the requirement list or workbench SHALL retain its search, filters and tab. Without a trusted entry, the action SHALL go to the current project's requirement list, including loading/error states.

#### Scenario: Filtered workbench round trip
- WHEN a user filters the workbench, opens a requirement and returns
- THEN the workbench and prior filter values are restored without navigating outside the project

#### Scenario: Direct link and untrusted return target
- WHEN detail is opened directly or a return target is external, cross-project or invalid
- THEN the return action opens the current project requirement list, not the supplied target

### Requirement: Reliable human review submission
Approval state SHALL be scoped to route project and requirement. Loading failures SHALL NOT be represented as unsubmitted state. Mutations SHALL be mutually exclusive and preserve input after failure; stale responses SHALL NOT update another requirement.

#### Scenario: Approval load fails
- WHEN the state request fails
- THEN the card displays an inline error and retry, does not show a false unsubmitted state, and disables review mutations

#### Scenario: Submit succeeds or conflicts
- WHEN an authorized developer submits an unsubmitted or rejected requirement
- THEN the backend returns pending review with one new round/event and all detail summaries update
- AND a duplicate/concurrent submission returns a controlled conflict without another round/event or server error

#### Scenario: Failure preserves comment and permissions
- WHEN submission fails
- THEN the original comment remains visible with an inline error; no automatic resubmission or permission bypass occurs
- AND a conflict may refresh state read-only without submitting again

### Requirement: Read-only schema readiness before serving
Supported local/container startup paths SHALL verify the existing requirement-approval and PRD tables before serving requests. Missing tables SHALL stop startup with an actionable diagnostic, without performing new DDL. Existing initialization scripts MAY be run only against the explicitly identified isolated test database in this task. No new migration or compatibility path SHALL be introduced.

#### Scenario: Incomplete database
- WHEN a configured database lacks required requirement/approval/PRD tables
- THEN the read-only startup check fails, identifies the missing tables and performs no schema writes

#### Scenario: Original submission error is not assumed
- WHEN the original local database contains all required tables
- THEN isolated missing-table recovery is not claimed to fix the original error; a matching synthetic scenario must capture the failing request and backend error, or the original root cause remains explicitly unconfirmed
