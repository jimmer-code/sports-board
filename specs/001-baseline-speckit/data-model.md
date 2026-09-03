# Data Model: SportsBoard Baseline Migration

## SportsSlate

Represents one schedule request and response window.

- `generatedAt`: ISO timestamp for response generation
- `timezone`: IANA timezone name
- `dayCount`: requested day count
- `days`: ordered ScheduleDay list
- `events`: flattened Event list
- `eventsByDay`: map of day key to Event list
- `sources`: map of sport key to SourceStatus
- `warnings`: list of warning strings
- `hasLive`: boolean
- `cacheStatus`: `fresh`, `stale`, or `miss`
- `cacheAge`: numeric age in seconds
- `refreshedAt`: ISO timestamp for last refresh
- `refreshing`: boolean indicating background refresh state
- `cache`: structured CacheMetadata object

## ScheduleDay

Represents one rendered day in the selected sports slate.

- `key`: stable date key
- `date`: ISO date
- `label`: user-facing label
- `weekday`: weekday display label
- `dateline`: summary derived from events on that day

## Event

Represents one normalized game, match, race, or session.

- `id`: stable source-derived identifier
- `sport`: sport key such as `nba`, `mlb`, `tennis`, `f1`, or optional `nhl`
- `status`: `live`, `upcoming`, or `final`
- `startTime`: ISO timestamp
- `dateKey`: ScheduleDay key
- `stage`: competition or session context
- `venue`: optional venue/circuit description
- `broadcast`: optional broadcast list
- `clock`: optional live clock
- `period`: optional live period or inning information
- `importance`: numeric importance score
- `heroEligible`: boolean
- `tier`: optional display tier
- `story`: optional short event story
- `homeTeam` and `awayTeam`: Participant objects for team sports
- `home` and `away`: frontend-compatible Participant aliases
- `players`, `sets`, `setsWon`, `currentSet`: tennis-specific fields when applicable
- `raceName`, `session`, `circuit`, `track`: F1-specific fields when applicable

## Participant

Represents a team, player, or sport participant.

- `code`: abbreviation or generated initials
- `name`: display name
- `city`: optional location
- `record`: optional season or match record
- `score`: numeric or string score when available
- `country`: optional country code/name
- `logoKey`: optional UI metadata key

## SourceStatus

Represents a source retrieval result for a sport.

- `source`: source name such as `espn-api`, `f1api.dev`, or fallback identifier
- `status`: `ok`, `empty`, `stale`, `error`, or `unsupported`
- `fetchedAt`: optional ISO timestamp
- `message`: optional warning or error message

## CacheMetadata

Represents whole-response cache state included in schedule responses.

- `key`: hashed request key
- `status`: `fresh`, `stale`, or `miss`
- `age`: response age in seconds
- `refreshedAt`: last refresh timestamp
- `refreshing`: whether a background refresh is in progress

## UserPreference

Represents local browser preferences.

- `theme`: `light` or `dark`
