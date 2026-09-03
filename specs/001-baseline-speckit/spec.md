# Feature Specification: SportsBoard Baseline Migration

**Feature Branch**: `001-baseline-speckit`

**Created**: 2026-06-08

**Status**: Draft

**Input**: User description: "Migrate the completed sports-board project into Spec Kit as a baseline without rebuilding the existing implementation."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - View the Three-Day Sports Slate (Priority: P1)

A user opens SportsBoard and immediately sees the current sports slate for the next three sports days, with live, upcoming, and completed events presented in a scannable dashboard.

**Why this priority**: This is the core value of the project. If this story works, the dashboard is useful even before advanced exploration or operational hardening is considered.

**Independent Test**: Start the local service, open the dashboard, and verify that the primary view loads three days of schedule information with event cards, day labels, and status indicators.

**Acceptance Scenarios**:

1. **Given** the dashboard is available, **When** the user opens the home page, **Then** the user sees a three-day sports schedule with day tabs and event counts.
2. **Given** events are available for the selected day, **When** the dashboard renders, **Then** events are grouped by day and sorted so live events appear before upcoming and final events.
3. **Given** important events are present, **When** the selected day is viewed, **Then** those events are emphasized without hiding the rest of the schedule.

---

### User Story 2 - Explore and Inspect Events (Priority: P2)

A user narrows the schedule by sport or status, opens an event, and reviews useful matchup, broadcast, venue, score, tennis, or racing details without losing context.

**Why this priority**: Filtering and detail inspection make the dashboard practical once a day has many events.

**Independent Test**: Load a populated schedule, toggle sport and status filters, clear filters, open a card, close the detail panel, and confirm the selected day remains stable.

**Acceptance Scenarios**:

1. **Given** multiple sports are present, **When** the user selects one or more sport filters, **Then** the event list only shows matching sports until filters are cleared.
2. **Given** live, upcoming, or final events exist, **When** the user selects a status filter, **Then** only matching events remain visible.
3. **Given** an event card is visible, **When** the user opens it, **Then** the dashboard shows a detail panel with relevant event information.
4. **Given** a user changes the visual theme, **When** the page is refreshed, **Then** the selected theme is restored.

---

### User Story 3 - Operate a Reliable Local Schedule Service (Priority: P3)

An operator runs SportsBoard locally and receives normalized schedule data from supported sources with input validation, cache metadata, warnings, and graceful failure behavior.

**Why this priority**: The visible dashboard depends on reliable local service behavior, and future work needs this behavior documented as the baseline contract.

**Independent Test**: Call the schedule endpoint with valid and invalid query parameters, inspect the response shape, verify cache metadata appears, and confirm invalid input returns structured errors.

**Acceptance Scenarios**:

1. **Given** a valid schedule request, **When** the local service responds, **Then** the response includes normalized days, events, events grouped by day, source statuses, warnings, live-state metadata, and cache metadata.
2. **Given** an invalid day count, date, timezone, or empty sport list, **When** the request is made, **Then** the service returns a structured client error.
3. **Given** one supported source is unavailable, **When** at least one other requested source succeeds or has usable cached data, **Then** the service returns the available schedule data with warnings.
4. **Given** all requested sources fail, **When** no usable data is available, **Then** the service returns a structured upstream failure response.

---

### Edge Cases

- The requested `days` value is below 1, above 7, or not an integer.
- The requested `start` value is not a valid `YYYY-MM-DD` date.
- The requested timezone is missing, blank, or unsupported.
- The requested sports list is empty or includes unsupported sports.
- External sports sources are slow, unavailable, empty, or return data in an unexpected shape.
- The dashboard is opened before schedule data is available.
- The selected day no longer exists after a refresh.
- There are no events after applying filters.
- The user opens the legacy sports-kanban route.
- The app is used before 05:00 in the selected timezone, when the sports slate should still align with the previous calendar date.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST present a three-day sports slate starting from the effective sports slate date in the requested timezone.
- **FR-002**: System MUST support NBA, MLB, tennis, and F1 as the default sports set, with optional NHL support in the data layer.
- **FR-003**: Users MUST be able to switch between schedule days and see event counts for each day.
- **FR-004**: Users MUST be able to distinguish live, upcoming, and final events, including a visible live-event count when live events exist.
- **FR-005**: Users MUST be able to filter events by sport and by event status, then clear all filters.
- **FR-006**: System MUST emphasize high-importance events while preserving access to all other events for the same day.
- **FR-007**: Users MUST be able to open event details that show relevant matchup, participant, score, venue, broadcast, tennis, or F1 session information when available.
- **FR-008**: System MUST preserve the user's selected visual theme across page reloads.
- **FR-009**: System MUST provide loading, empty, error, and retry states for schedule retrieval.
- **FR-010**: System MUST provide normalized schedule data containing days, events, events grouped by day, source statuses, warnings, live-state metadata, and cache metadata.
- **FR-011**: System MUST validate schedule request parameters and return structured client errors for invalid values.
- **FR-012**: System MUST cache whole schedule responses and source data, return fresh or stale cache metadata, and avoid duplicate background refreshes for the same request key.
- **FR-013**: System MUST surface source warnings and partial-source failures without failing the whole schedule when usable data remains.
- **FR-014**: System MUST prune old cache files so local cache storage remains bounded.
- **FR-015**: System MUST serve the dashboard home page, static assets, health status, and the legacy route redirect needed by the current deployment shape.

### Key Entities *(include if feature involves data)*

- **Sports Slate**: A requested schedule window with a start date, day count, timezone, requested sports, source status, warnings, and cache metadata.
- **Schedule Day**: A day in the slate with a stable key, display label, dateline, and associated event count.
- **Event**: A normalized sports occurrence with sport, status, start time, participants, venue, broadcast, source details, importance, and sport-specific fields.
- **Participant**: A team, player, driver, or session participant with display name, optional abbreviation, score, record, country, or visual metadata.
- **Source Status**: The retrieval result for a sport or data source, including status, source name, fetched time, and warning or error message.
- **Cache Metadata**: Cache key, status, age, refresh time, and background refresh state.
- **User Preference**: Local UI preference such as theme selection.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A fresh local setup can build the frontend, start the local service, and load the dashboard home page successfully.
- **SC-002**: A valid one-day schedule request returns a structured response with `days`, `events`, `eventsByDay`, `sources`, `warnings`, `hasLive`, and cache metadata fields.
- **SC-003**: Invalid `days`, `start`, timezone, or empty sports requests return structured 400-level responses with a message and retry hint.
- **SC-004**: Fresh or stale cache hits include cache status, age, refresh time, and refresh-in-progress metadata.
- **SC-005**: The dashboard can be refreshed without losing the selected visual theme.
- **SC-006**: The legacy route redirects to the dashboard home page.
- **SC-007**: Build and smoke validation commands complete without syntax or bundling errors.

## Assumptions

- The migration captures the current completed project as the baseline and does not introduce new product scope.
- The intended runtime is a local dashboard accessed through a browser.
- Network access to external sports data sources can vary, so warnings and cache behavior are part of normal operation.
- The default user timezone is Asia/Shanghai unless a different timezone is requested.
- Dedicated automated unit and integration test suites are not currently present; migration validation relies on build, syntax, endpoint, and smoke checks until tests are added in a later feature.
