UPDATE team_squad_snapshots
SET expires_at = strftime('%Y-%m-%dT%H:%M:%f+00:00', datetime(fetched_at, '+60 days'))
WHERE provider = 'apifootball';

UPDATE source_records
SET
    sync_cadence = '2_months',
    expires_at = strftime('%Y-%m-%dT%H:%M:%f+00:00', datetime(fetched_at, '+60 days'))
WHERE provider = 'apifootball'
  AND source = 'API-Football v3 squads';
