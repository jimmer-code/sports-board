import React from 'react';
import {
  getSportColor,
  getEventKicker,
  getEventTitle,
  getEventStory,
  displayVenue,
  displayTeamName,
  displayTeamAbbreviation,
  displayTeamCode,
  formatTeamSub,
  TeamLogo,
  F1TrackVisual,
  formatTennisPlayerSub,
  tennisPlayerNamePair,
  FlagIcon,
} from './shared-helpers.jsx';

function DetailPanel({ event, onClose }) {
  const color = getSportColor(event);
  React.useEffect(() => {
    const h = (e) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', h);
    // Lock body scroll while modal is open, restore previous overflow on close.
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', h);
      document.body.style.overflow = prevOverflow;
    };
  }, [onClose]);
  return (
    <div className="vd-dp-overlay" onClick={onClose}>
      <div
        className="vd-dp"
        onClick={(e) => e.stopPropagation()}
        style={{ '--accent': color }}
      >
        <div className="vd-dp-band" style={{ background: color }} />
        <div className="vd-dp-head">
          <div className="vd-dp-kicker">
            <span className="vd-eyebrow" style={{ color: color }}>{getEventKicker(event)}</span>
          </div>
          <button className="vd-dp-close" onClick={onClose} aria-label="关闭">
            <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
              <path d="M2 2L12 12M2 12L12 2" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            </svg>
          </button>
        </div>
        {event.headline && (
          <h2 className="vd-dp-title">{getEventTitle(event)}</h2>
        )}
        {getEventStory(event) && (
          <p className="vd-dp-headline">{getEventStory(event)}</p>
        )}
        {event.tags && event.tags.length > 0 && (
          <div className="vd-dp-head-meta">
            {event.tags.map((t) => (
              <span key={t} className="vd-dp-tag">#{t}</span>
            ))}
          </div>
        )}
        <div className="vd-dp-status">
          <div>
            <div className="vd-eyebrow">状态</div>
            <div className="vd-dp-status-val">
              {event.status === 'live' && (
                <>
                  <span className="vd-live-dot" />
                  <span style={{ color: 'var(--live)' }}>直播</span>
                  <span style={{ marginLeft: 8, color: 'var(--text-primary)' }}>{event.clock}</span>
                </>
              )}
              {event.status === 'final' && <span>终场</span>}
              {event.status === 'upcoming' && <span>即将开赛</span>}
            </div>
          </div>
          {event.time && (
            <div style={{ textAlign: 'right' }}>
              <div className="vd-eyebrow">{event.status === 'live' ? '当前' : '开赛'}</div>
              <div className="vd-dp-time">{event.time}</div>
            </div>
          )}
        </div>

        <div className="vd-dp-body">
          {event.sport === 'f1' ? <DetailF1 event={event} color={color} />
            : event.sport === 'tennis' ? <DetailTennis event={event} color={color} />
            : <DetailMatchup event={event} color={color} />}
        </div>

        <div className="vd-dp-info">
          <DetailRow label="场馆" value={displayVenue(event.venue || event.circuit)} />
          {event.attendance && <DetailRow label="观众" value={event.attendance} />}
          {event.series && <DetailRow label="系列赛" value={event.series} />}
          {event.circuitLen && <DetailRow label="赛道长度" value={event.circuitLen} />}
          {event.laps && <DetailRow label="圈数" value={event.laps + ' 圈'} />}
        </div>
      </div>
    </div>
  );
}

function DetailRow({ label, value }) {
  return (
    <div className="vd-dp-row">
      <span className="vd-eyebrow">{label}</span>
      <span className="vd-dp-row-val">{value}</span>
    </div>
  );
}

function DetailMatchup({ event, color }) {
  const isLive = event.status === 'live';
  const isFinal = event.status === 'final';
  const hasScore = event.away.score !== undefined && event.away.score !== null
    && event.home.score !== undefined && event.home.score !== null;
  const showLines = (isLive || isFinal) && event.linescores
    && event.linescores.away && event.linescores.away.length > 0;
  const awayLines = showLines ? event.linescores.away : [];
  const homeLines = showLines ? event.linescores.home || [] : [];
  const lineCount = Math.max(awayLines.length, homeLines.length);
  const padLines = (values) => Array.from({ length: lineCount }, (_, index) => values[index]);
  return (
    <div className="vd-dp-matchup">
      <div className="vd-dp-team">
        <TeamLogo team={event.away} className="vd-dp-team-mark" />
        <div className="vd-dp-team-info">
          <div className="vd-dp-team-name">
            {displayTeamName(event.away)}
            {displayTeamAbbreviation(event.away) && (
              <span className="vd-dp-team-code">{displayTeamAbbreviation(event.away)}</span>
            )}
          </div>
          <div className="vd-dp-team-sub">{formatTeamSub(event.away)}</div>
        </div>
        {hasScore && (
          <div className={'vd-dp-team-score' + (isLive ? ' vd-dp-team-score-live' : '')}>
            {event.away.score}
          </div>
        )}
      </div>
      <div className="vd-dp-matchup-sep" />
      <div className="vd-dp-team">
        <TeamLogo team={event.home} className="vd-dp-team-mark" color={color} />
        <div className="vd-dp-team-info">
          <div className="vd-dp-team-name">
            {displayTeamName(event.home)}
            {displayTeamAbbreviation(event.home) && (
              <span className="vd-dp-team-code">{displayTeamAbbreviation(event.home)}</span>
            )}
          </div>
          <div className="vd-dp-team-sub">{formatTeamSub(event.home)}</div>
        </div>
        {hasScore && (
          <div className={'vd-dp-team-score' + (isLive ? ' vd-dp-team-score-live' : '')}>
            {event.home.score}
          </div>
        )}
      </div>
      {showLines && (
        <div className="vd-dp-matchup-lines" style={{ '--vd-dp-line-cols': lineCount }}>
          <div className="vd-dp-matchup-lines-head">
            <span className="vd-dp-matchup-lines-label">{isLive ? '实时 · 各节比分' : '各节比分'}</span>
            {isLive && event.clock && <span className="vd-dp-matchup-lines-clock">{event.clock}</span>}
          </div>
          <div className="vd-dp-matchup-lines-row">
            <span className="vd-dp-matchup-lines-name">{displayTeamCode(event.away.code) || '客'}</span>
            <div className="vd-dp-matchup-lines-cells">
              {padLines(awayLines).map((v, i) => (
                <span key={i} className={v === undefined ? 'vd-dp-matchup-lines-empty' : undefined}>
                  {v ?? ''}
                </span>
              ))}
            </div>
          </div>
          <div className="vd-dp-matchup-lines-row">
            <span className="vd-dp-matchup-lines-name">{displayTeamCode(event.home.code) || '主'}</span>
            <div className="vd-dp-matchup-lines-cells">
              {padLines(homeLines).map((v, i) => (
                <span key={i} className={v === undefined ? 'vd-dp-matchup-lines-empty' : undefined}>
                  {v ?? ''}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function renderDetailTennisName(player) {
  const pair = tennisPlayerNamePair(player);
  return (
    <div className="vd-dp-team-name vd-entity-name" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
      <FlagIcon country={player?.country} size={16} />
      <span className="vd-entity-name-primary">{pair.primary}</span>
      {pair.secondary ? <span className="vd-entity-name-secondary">{pair.secondary}</span> : null}
    </div>
  );
}

function DetailTennis({ event, color }) {
  const sets = event.sets;
  const setsWon = event.setsWon || { away: 0, home: 0 };
  const currentSet = event.currentSet;
  if (!sets || !sets.away || sets.away.length === 0) {
    return (
      <div className="vd-dp-tennis">
        <div className="vd-dp-tennis-player">
          {renderDetailTennisName(event.away)}
          <div className="vd-dp-team-sub">{formatTennisPlayerSub(event.away)}</div>
        </div>
        <span className="vd-dp-vs">VS</span>
        <div className="vd-dp-tennis-player">
          {renderDetailTennisName(event.home)}
          <div className="vd-dp-team-sub">{formatTennisPlayerSub(event.home)}</div>
        </div>
      </div>
    );
  }
  const setCount = Math.max(sets.away.length, sets.home.length);
  return (
    <div className="vd-dp-tennis vd-dp-tennis-with-score">
      <div className="vd-dp-tennis-players">
        <div className="vd-dp-tennis-player">
          {renderDetailTennisName(event.away)}
          <div className="vd-dp-team-sub">{formatTennisPlayerSub(event.away)}</div>
        </div>
        <div className="vd-dp-tennis-sep" />
        <div className="vd-dp-tennis-player">
          {renderDetailTennisName(event.home)}
          <div className="vd-dp-team-sub">{formatTennisPlayerSub(event.home)}</div>
        </div>
      </div>
      <div
        className="vd-dp-tennis-scoreboard"
        style={{ '--vd-dp-ts-cols': setCount }}
      >
        <div className="vd-dp-tennis-row vd-dp-tennis-row-head">
          <span className="vd-dp-tennis-cell vd-dp-tennis-name-cell">选手</span>
          {Array.from({ length: setCount }).map((_, i) => (
            <span
              key={i}
              className={'vd-dp-tennis-cell' + (currentSet && currentSet.setNumber === i + 1 ? ' vd-dp-tennis-cell-current' : '')}
            >S{i + 1}</span>
          ))}
          <span className="vd-dp-tennis-cell vd-dp-tennis-cell-total">盘</span>
        </div>
        <div className="vd-dp-tennis-row">
          <span className="vd-dp-tennis-cell vd-dp-tennis-name-cell">{displayTeamName(event.away)}</span>
          {sets.away.map((s, i) => (
            <span
              key={i}
              className={
                'vd-dp-tennis-cell' +
                (s.winner === true ? ' vd-dp-tennis-cell-won' : '') +
                (s.winner === false ? ' vd-dp-tennis-cell-lost' : '') +
                (currentSet && currentSet.setNumber === i + 1 ? ' vd-dp-tennis-cell-current' : '')
              }
            >
              {s.value}{s.tiebreak != null && <span className="vd-dp-tennis-tb">({s.tiebreak})</span>}
            </span>
          ))}
          <span className="vd-dp-tennis-cell vd-dp-tennis-cell-total">{setsWon.away}</span>
        </div>
        <div className="vd-dp-tennis-row">
          <span className="vd-dp-tennis-cell vd-dp-tennis-name-cell">{displayTeamName(event.home)}</span>
          {sets.home.map((s, i) => (
            <span
              key={i}
              className={
                'vd-dp-tennis-cell' +
                (s.winner === true ? ' vd-dp-tennis-cell-won' : '') +
                (s.winner === false ? ' vd-dp-tennis-cell-lost' : '') +
                (currentSet && currentSet.setNumber === i + 1 ? ' vd-dp-tennis-cell-current' : '')
              }
            >
              {s.value}{s.tiebreak != null && <span className="vd-dp-tennis-tb">({s.tiebreak})</span>}
            </span>
          ))}
          <span className="vd-dp-tennis-cell vd-dp-tennis-cell-total">{setsWon.home}</span>
        </div>
      </div>
      {event.status === 'live' && currentSet && (
        <div className="vd-dp-tennis-live">
          <span className="vd-dp-tennis-live-dot" />
          第 {currentSet.setNumber} 盘进行中 · {currentSet.away} – {currentSet.home}
        </div>
      )}
      {getEventStory(event) && (
        <div className="vd-dp-tennis-story">{getEventStory(event)}</div>
      )}
    </div>
  );
}

function DetailF1({ event, color }) {
  return (
    <div className="vd-dp-f1">
      <div className="vd-dp-f1-track-art" aria-hidden="true">
        <F1TrackVisual color={color} />
      </div>
      <div className="vd-dp-f1-circuit">{event.circuit}</div>
      <div className="vd-dp-f1-stage">{event.stage}</div>
      <div className="vd-dp-f1-meta">
        <span>{event.circuitLen}</span>
        <span>·</span>
        <span>{event.laps || 66} 圈</span>
      </div>
    </div>
  );
}

export default DetailPanel;
