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
  cachedLogoUrl,
  formatTennisPlayerSub,
  tennisPlayerNamePair,
  FlagIcon,
  formatOutcomeLabel,
  eventHasScore,
  eventWinnerSide,
  formatUpcomingLabel,
} from './shared-helpers.jsx';

function DetailPanel({ event, onClose }) {
  const color = getSportColor(event);
  const outcome = event.outcome || null;
  const outcomeLabel = formatOutcomeLabel(outcome);
  const isLive = event.status === 'live';
  const isFinal = event.status === 'final';
  const isUpcoming = event.status === 'upcoming';
  const timeLabel = isFinal
    ? [event.dateKey, event.time].filter(Boolean).join(' ')
    : isUpcoming
      ? formatUpcomingLabel(event)
      : event.time;
  const timeEyebrow = isLive ? '当前' : isFinal ? '完赛时间' : '开赛';

  // Match detail is available for NBA box scores, tennis player profiles and
  // F1 session results (only when the event id is a f1 session id).
  const f1SessionIdPattern = /^f1-\d+-(fp1|fp2|fp3|sprintQualy|sprintRace|qualy|race)$/;
  const isF1Detail = event.sport === 'f1' && f1SessionIdPattern.test(String(event.id || ''));
  const supportsMatchDetail = event.sport === 'nba' || event.sport === 'tennis' || isF1Detail;
  const [matchDetail, setMatchDetail] = React.useState(null);
  const [matchDetailState, setMatchDetailState] = React.useState('idle');

  React.useEffect(() => {
    if (!supportsMatchDetail) {
      setMatchDetail(null);
      setMatchDetailState('idle');
      return undefined;
    }
    const controller = new AbortController();
    let cancelled = false;
    let timer = null;
    setMatchDetail(null);
    setMatchDetailState('loading');

    const load = async (silent) => {
      if (!silent) setMatchDetailState('loading');
      try {
        const params = new URLSearchParams({
          sport: event.sport,
          id: event.id,
          // Backend accepts only atp|wta; event.tour carries categories such as
          // "atp1000"/"wta1000", so map that to the league param.
          league: event.sport === 'tennis' ? tennisLeagueParam(event) : '',
        });
        const resp = await fetch(`/api/match-detail?${params.toString()}`, {
          signal: controller.signal,
        });
        const data = await resp.json().catch(() => ({}));
        if (cancelled) return;
        if (!resp.ok || data.error) {
          throw new Error(data.message || `HTTP ${resp.status}`);
        }
        setMatchDetail(data);
        setMatchDetailState('success');
      } catch (err) {
        if (cancelled || err.name === 'AbortError') return;
        // Keep already-rendered data on a failed live refresh.
        setMatchDetailState((prev) => (prev === 'success' ? prev : 'error'));
      }
    };

    load(false);
    if (event.sport === 'nba' && event.status === 'live') {
      timer = setInterval(() => load(true), 20000);
    }
    return () => {
      cancelled = true;
      controller.abort();
      if (timer !== null) clearInterval(timer);
    };
  }, [event.id, event.sport, event.tour, event.status, supportsMatchDetail]);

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
        className={`vd-dp${supportsMatchDetail ? ' vd-dp-wide' : ''}`}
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
              {isLive && (
                <>
                  <span className="vd-live-dot" />
                  <span style={{ color: 'var(--live)' }}>直播</span>
                  <span style={{ marginLeft: 8, color: 'var(--text-primary)' }}>{event.clock}</span>
                </>
              )}
              {isFinal && (
                <span data-outcome={outcome || undefined}>
                  {outcomeLabel ? `终场 · ${outcomeLabel}` : '终场'}
                </span>
              )}
              {isUpcoming && (
                <span data-outcome={outcome || undefined}>{outcomeLabel || '即将开赛'}</span>
              )}
            </div>
          </div>
          {timeLabel && (
            <div style={{ textAlign: 'right' }}>
              <div className="vd-eyebrow">{timeEyebrow}</div>
              <div className="vd-dp-time">{timeLabel}</div>
            </div>
          )}
        </div>

        <div className="vd-dp-body">
          {event.sport === 'f1' ? (
            <DetailF1
              event={event}
              color={color}
              summaryLaps={matchDetail?.summary?.laps}
              summary={matchDetail?.summary}
              results={matchDetail?.results}
              detailEvent={matchDetail?.event}
              detailStatus={matchDetail?.status}
            />
          )
            : event.sport === 'tennis' ? <DetailTennis event={event} color={color} />
            : <DetailMatchup event={event} color={color} />}
        </div>

        <MatchDetailBlock
          event={event}
          supportsDetail={supportsMatchDetail}
          state={matchDetailState}
          detail={matchDetail}
        />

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

// -------------------------------------------------------------
// Match detail blocks: NBA player box score / tennis player profile
// (CONTRACT F4)
// -------------------------------------------------------------
const F1_RACE_SESSIONS = new Set(['race', 'sprintRace']);

function f1TimeOrGap(row, isRaceLike, raceLaps, isRetired) {
  // "时间或差距": race winner shows total time, the rest their gap; practice /
  // qualifying sessions show the fastest lap (or gap when the time is missing).
  if (!isRaceLike) return row?.time || row?.gap || '—';
  if (isRetired) return '—';
  if (Number(row?.position) === 1) return row?.time || row?.gap || '—';
  if (row?.gap) return row.gap;
  // Classified drivers that finished laps down have no gap from ESPN; show the
  // lap difference against the winner instead of a misleading "—".
  const laps = Number(row?.laps);
  const winnerLaps = Number(raceLaps);
  if (Number.isFinite(laps) && Number.isFinite(winnerLaps) && laps < winnerLaps) {
    return `+${winnerLaps - laps} 圈`;
  }
  return row?.time || '—';
}

const F1_RETIRED_PATTERN = /retir|dnf|accident|collision|withdrawn|disqualif/i;

function F1DetailResults({ detail, event }) {
  const session = detail.session || {};
  const summary = detail.summary || {};
  const results = Array.isArray(detail.results) ? detail.results : [];
  const status = detail.status || session.status || event?.status || null;

  if (status === 'upcoming') {
    return (
      <section className="vd-dp-f1-results">
        <div className="vd-dp-f1-results-note">
          比赛尚未开始 · {formatUpcomingLabel(event)}
        </div>
      </section>
    );
  }
  if (status === 'live') {
    return (
      <section className="vd-dp-f1-results">
        <div className="vd-dp-f1-results-note">
          进行中{session.label ? ` · ${session.label}` : ''}
        </div>
      </section>
    );
  }
  if (results.length === 0) {
    return (
      <section className="vd-dp-f1-results">
        <div className="vd-dp-stats-error">暂无赛果数据</div>
      </section>
    );
  }

  const isRaceLike = F1_RACE_SESSIONS.has(session.key);
  const winnerLaps = Number(summary.laps)
    || (results.find((row) => Number(row?.position) === 1)?.laps)
    || null;
  const summaryBits = [
    session.label,
    summary.laps ? `${summary.laps} 圈` : null,
    summary.winner ? `冠军 ${summary.winner}` : null,
    summary.winnerTeam || null,
  ].filter(Boolean);

  return (
    <section className="vd-dp-f1-results">
      <div className="vd-dp-f1-results-head">
        <span className="vd-eyebrow">{session.label || '比赛结果'}</span>
        {summaryBits.length > 0 && (
          <span className="vd-dp-f1-results-summary">{summaryBits.join(' · ')}</span>
        )}
      </div>
      <table className="vd-dp-f1-result-table">
        <thead>
          <tr>
            <th>名次</th>
            <th>车手</th>
            <th>车队</th>
            <th>圈数</th>
            <th>{isRaceLike ? '时间/差距' : '最快圈/差距'}</th>
            {isRaceLike && <th>积分</th>}
            <th>状态</th>
          </tr>
        </thead>
        <tbody>
          {results.map((row, index) => {
            const position = Number(row?.position);
            const isPodium = Number.isFinite(position) && position >= 1 && position <= 3;
            const isRetired = F1_RETIRED_PATTERN.test(String(row?.status || ''));
            return (
              <tr
                key={`${position || index}-${row?.driver || row?.shortName || ''}`}
                data-podium={isPodium ? 'true' : undefined}
                data-retired={isRetired ? 'true' : undefined}
              >
                <td>{Number.isFinite(position) && position > 0 ? position : '—'}</td>
                <td>
                  <span className="vd-dp-f1-result-driver">{row?.driver || row?.shortName || '待定'}</span>
                  {row?.number && <span className="vd-dp-f1-result-number">#{row.number}</span>}
                </td>
                <td>{row?.team || '—'}</td>
                <td>{row?.laps ?? '—'}</td>
                <td>{f1TimeOrGap(row, isRaceLike, winnerLaps, isRetired)}</td>
                {isRaceLike && <td>{row?.points ?? '—'}</td>}
                <td>{row?.status || '—'}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

const DASH = '—';

function tennisLeagueParam(event) {
  const tour = String(event?.tour || '').toLowerCase();
  if (tour.includes('wta')) return 'wta';
  if (tour.includes('atp')) return 'atp';
  const division = String(event?.tennisDivision || event?.division || '').toLowerCase();
  if (division === 'women' || division === 'wta') return 'wta';
  if (division === 'men' || division === 'atp') return 'atp';
  return '';
}

function formatStatValue(value) {
  if (value === null || value === undefined || value === '') return DASH;
  return String(value);
}

function MatchDetailBlock({ event, supportsDetail, state, detail }) {
  if (!supportsDetail) return null;
  const isF1 = event.sport === 'f1';
  const sectionClass = isF1 ? 'vd-dp-f1-results' : 'vd-dp-stats';

  if (state === 'error' || (state === 'success' && !detail)) {
    return (
      <section className={sectionClass}>
        <div className="vd-dp-stats-error">详细数据暂不可用</div>
      </section>
    );
  }

  if (state === 'loading' || state === 'idle') {
    return (
      <section className={sectionClass}>
        <div className="vd-dp-stats-loading">正在调取详细数据…</div>
      </section>
    );
  }

  if (!detail) {
    return (
      <section className={sectionClass}>
        <div className="vd-dp-stats-error">详细数据暂不可用</div>
      </section>
    );
  }

  if (isF1) {
    const f1Status = detail.status || event.status || null;
    // The circuit block already shows "比赛尚未开始/进行中"; avoid a duplicate note.
    if (f1Status === 'upcoming' || f1Status === 'live') return null;
    return <F1DetailResults detail={detail} event={event} />;
  }

  const data = detail.data || {};
  if (event.sport === 'nba') {
    const teams = Array.isArray(data.teams) ? data.teams : [];
    const leaders = Array.isArray(data.leaders) ? data.leaders : [];
    const detailStatus = detail.status || data.status || null;
    const hasPlayers = teams.some((team) => Array.isArray(team?.players) && team.players.length > 0);
    // Before tip-off ESPN only returns season averages (no box score); show a
    // hint instead of an empty table with misleading "本场" totals.
    if (detailStatus === 'upcoming' || (teams.length > 0 && !hasPlayers)) {
      return (
        <section className="vd-dp-stats">
          <div className="vd-dp-stats-error">赛前暂无球员数据，开赛后自动更新</div>
        </section>
      );
    }
    if (teams.length === 0) {
      return (
        <section className="vd-dp-stats">
          <div className="vd-dp-stats-error">详细数据暂不可用</div>
        </section>
      );
    }
    return <NbaDetailStats teams={teams} leaders={leaders} />;
  }
  const players = Array.isArray(data.players) ? data.players : [];
  if (players.length === 0) {
    return (
      <section className="vd-dp-stats">
        <div className="vd-dp-stats-error">详细数据暂不可用</div>
      </section>
    );
  }
  return <TennisDetailStats players={players} event={event} />;
}

const NBA_STAT_COLUMNS = [
  { key: 'min', label: 'MIN' },
  { key: 'pts', label: 'PTS', className: 'vd-dp-stat-pts' },
  { key: 'reb', label: 'REB' },
  { key: 'ast', label: 'AST' },
  { key: 'stl', label: 'STL' },
  { key: 'blk', label: 'BLK' },
  { key: 'to', label: 'TO' },
  { key: 'fg', label: 'FG' },
  { key: 'threePt', label: '3PT' },
  { key: 'ft', label: 'FT' },
  { key: 'plusMinus', label: '±' },
];

function NbaDetailStats({ teams, leaders }) {
  return (
    <section className="vd-dp-stats">
      <div className="vd-dp-stats-head">
        <span className="vd-eyebrow">球员数据</span>
        <span className="vd-dp-stats-note">本场 · ESPN</span>
      </div>
      <div className="vd-dp-stats-teams">
        {teams.map((team, teamIndex) => {
          const players = Array.isArray(team?.players) ? team.players : [];
          const teamStats = Array.isArray(team?.teamStats) ? team.teamStats : [];
          return (
            <div
              className="vd-dp-stats-team"
              key={team?.abbreviation || team?.name || teamIndex}
            >
              <div className="vd-dp-stats-team-head">
                {team?.logo && (
                  <img
                    className="vd-dp-stats-team-logo"
                    src={cachedLogoUrl(team.logo)}
                    alt=""
                    onError={(e) => { e.currentTarget.style.display = 'none'; }}
                  />
                )}
                <span className="vd-dp-stats-team-name">{team?.name || DASH}</span>
                {team?.homeAway && (
                  <span className="vd-dp-stats-team-side">
                    {team.homeAway === 'home' ? '主' : team.homeAway === 'away' ? '客' : team.homeAway}
                  </span>
                )}
                {team?.score !== null && team?.score !== undefined && (
                  <span className="vd-dp-stats-team-score">{team.score}</span>
                )}
              </div>
              {teamStats.length > 0 && (
                <div className="vd-dp-stats-team-totals">
                  {teamStats.map((stat, statIndex) => (
                    <span className="vd-dp-stat-chip" key={`${stat?.label}-${statIndex}`}>
                      <span className="vd-dp-stat-chip-label">{stat?.label || ''}</span>
                      <span className="vd-dp-stat-chip-value">{formatStatValue(stat?.displayValue)}</span>
                    </span>
                  ))}
                </div>
              )}
              <div className="vd-dp-stats-table-wrap">
                <table className="vd-dp-stats-table">
                  <thead>
                    <tr>
                      <th>球员</th>
                      {NBA_STAT_COLUMNS.map((col) => (
                        <th key={col.key}>{col.label}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {players.map((player, playerIndex) => {
                      const isDnp = player?.didNotPlay === true;
                      return (
                        <tr
                          key={`${player?.name || player?.shortName || 'player'}-${playerIndex}`}
                          data-starter={player?.starter ? 'true' : undefined}
                          className={isDnp ? 'dnp' : undefined}
                        >
                          <td className="vd-dp-stat-player">
                            <span className="vd-dp-stat-name">
                              {player?.name || player?.shortName || DASH}
                            </span>
                            {player?.jersey && (
                              <span className="vd-dp-stat-jersey">#{player.jersey}</span>
                            )}
                            {player?.position && (
                              <span className="vd-dp-stat-pos">{player.position}</span>
                            )}
                            {player?.starter === true && (
                              <span className="vd-dp-stat-starter">先发</span>
                            )}
                            {isDnp && (
                              <span className="vd-dp-stat-dnp">未出战</span>
                            )}
                          </td>
                          {NBA_STAT_COLUMNS.map((col) => (
                            <td key={col.key} className={col.className}>
                              {isDnp ? DASH : formatStatValue(player?.[col.key])}
                            </td>
                          ))}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          );
        })}
      </div>
      {leaders.length > 0 && (
        <div className="vd-dp-leaders">
          {leaders.map((team, teamIndex) => {
            const categories = Array.isArray(team?.categories) ? team.categories : [];
            return (
              <div className="vd-dp-leaders-row" key={team?.team || team?.teamAbbreviation || teamIndex}>
                <span className="vd-dp-leaders-team">
                  {team?.teamAbbreviation || team?.team || DASH}
                </span>
                {categories.map((category, categoryIndex) => {
                  const top = Array.isArray(category?.players) ? category.players[0] : null;
                  return (
                    <span
                      className="vd-dp-leader-chip"
                      key={`${category?.name}-${categoryIndex}`}
                      title={top?.name || ''}
                    >
                      <span className="vd-dp-leader-label">{category?.name || ''}</span>
                      <strong className="vd-dp-leader-value">{formatStatValue(top?.value)}</strong>
                    </span>
                  );
                })}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}

function TennisDetailStats({ players, event }) {
  const winnerSide = eventWinnerSide(event);
  return (
    <section className="vd-dp-stats">
      <div className="vd-dp-stats-head">
        <span className="vd-eyebrow">球员资料 · 生涯数据</span>
      </div>
      <div className="vd-dp-tennis-profiles">
        {players.map((player, index) => {
          const profile = player?.profile || {};
          const career = player?.career || {};
          const fallbackName = player?.side
            ? displayTeamName(player.side === 'away' ? event.away : event.home)
            : '';
          const name = player?.name || fallbackName || DASH;
          const side = player?.side || null;
          const isWinner = player?.winner === true
            || (player?.winner == null && side !== null && winnerSide === side);
          const singles = (career.singlesWon !== null && career.singlesWon !== undefined)
            || (career.singlesLost !== null && career.singlesLost !== undefined)
            ? `${career.singlesWon ?? 0} 胜 ${career.singlesLost ?? 0} 负`
            : DASH;
          return (
            <div
              className="vd-dp-profile"
              key={`${side || 'player'}-${index}`}
              data-winner={isWinner ? 'true' : undefined}
            >
              <div className="vd-dp-profile-head">
                {profile.headshot ? (
                  <img
                    className="vd-dp-profile-photo"
                    src={profile.headshot}
                    alt=""
                    onError={(e) => { e.currentTarget.style.display = 'none'; }}
                  />
                ) : (
                  <FlagIcon country={profile.country} size={18} />
                )}
                <span className="vd-dp-profile-name">{name}</span>
                {isWinner && <span className="vd-dp-profile-winner">胜</span>}
              </div>
              <dl className="vd-dp-profile-grid">
                <div><dt>年龄</dt><dd>{formatStatValue(profile.age)}</dd></div>
                <div><dt>持拍手</dt><dd>{formatStatValue(profile.hand)}</dd></div>
                <div><dt>身高</dt><dd>{formatStatValue(profile.height)}</dd></div>
                <div><dt>体重</dt><dd>{formatStatValue(profile.weight)}</dd></div>
                <div><dt>出生地</dt><dd>{formatStatValue(profile.birthPlace)}</dd></div>
                <div><dt>转职业</dt><dd>{formatStatValue(profile.debutYear)}</dd></div>
                <div><dt>生涯单打</dt><dd>{singles}</dd></div>
                <div><dt>单打冠军</dt><dd>{formatStatValue(career.singlesTitles)}</dd></div>
              </dl>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function eventSideName(event, side) {
  if (!event || !side) return '';
  return displayTeamName(side === 'away' ? event.away : event.home) || '';
}

function buildOutcomeNarrative(event, outcome) {
  const label = formatOutcomeLabel(outcome);
  const isTennis = event.sport === 'tennis';
  const winnerSide = eventWinnerSide(event);
  const winner = eventSideName(event, winnerSide);
  const loserSide = winnerSide === 'away' ? 'home' : winnerSide === 'home' ? 'away' : null;
  const loser = eventSideName(event, loserSide);
  if (outcome === 'walkover') {
    if (isTennis && winner && loser) return <><strong>{winner}</strong> 不战而胜（{loser} 退赛）</>;
    if (winner) return <><strong>{winner}</strong> 不战而胜</>;
    return label;
  }
  if (outcome === 'retired') {
    if (isTennis && winner && loser) return <>{loser} 退赛，<strong>{winner}</strong> 获胜</>;
    if (winner) return <><strong>{winner}</strong> 获胜</>;
    return label;
  }
  if (outcome === 'defaulted') {
    if (winner && loser) return <>{loser} 判负，<strong>{winner}</strong> 获胜</>;
    return label;
  }
  return label;
}

function ResultBanner({ event, outcome }) {
  const label = formatOutcomeLabel(outcome);
  if (!label) return null;
  return (
    <div className="sb-result-banner" data-outcome={outcome}>
      {buildOutcomeNarrative(event, outcome)}
    </div>
  );
}

function DetailMatchup({ event, color }) {
  const isLive = event.status === 'live';
  const isFinal = event.status === 'final';
  const outcome = event.outcome || null;
  const hasScore = eventHasScore(event);
  const showOutcomeBanner = isFinal && !hasScore && Boolean(formatOutcomeLabel(outcome));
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
      {showOutcomeBanner && <ResultBanner event={event} outcome={outcome} />}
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
  const isFinal = event.status === 'final';
  const outcome = event.outcome || null;
  const showOutcomeBanner = isFinal && Boolean(formatOutcomeLabel(outcome));
  if (!eventHasScore(event)) {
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
        {showOutcomeBanner && <ResultBanner event={event} outcome={outcome} />}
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
      {showOutcomeBanner && <ResultBanner event={event} outcome={outcome} />}
      {event.status === 'live' && currentSet && (
        <div className="vd-dp-tennis-live">
          <span className="vd-dp-tennis-live-dot" />
          第 {currentSet.setNumber} 盘进行中 · {currentSet.away} – {currentSet.home}
        </div>
      )}
    </div>
  );
}

const CIRCUIT_TYPE_LABELS = {
  street: '街道赛',
  race: '永久赛道',
  permanent: '永久赛道',
  road: '永久赛道',
  track: '永久赛道',
};
const CIRCUIT_DIRECTION_LABELS = {
  clockwise: '顺时针',
  'anti-clockwise': '逆时针',
  anticlockwise: '逆时针',
  counterclockwise: '逆时针',
};

function circuitStatBits(circuit, fallbackLaps) {
  if (!circuit) return [];
  const type = String(circuit.circuitType || '').toLowerCase();
  const direction = String(circuit.circuitDirection || '').toLowerCase();
  const laps = circuit.circuitLaps ?? fallbackLaps;
  return [
    circuit.circuitLength || null,
    circuit.circuitTurns ? `${circuit.circuitTurns} 弯` : null,
    laps ? `${laps} 圈` : null,
    CIRCUIT_TYPE_LABELS[type] || circuit.circuitType || null,
    CIRCUIT_DIRECTION_LABELS[direction] || circuit.circuitDirection || null,
  ].filter(Boolean);
}

function DetailF1({ event, color, summaryLaps, summary, results, detailEvent, detailStatus }) {
  // Prefer the live session summary from /api/match-detail; fall back to the
  // schedule event. Never invent a lap count when neither is known.
  const laps = Number(summaryLaps) || Number(event.laps) || null;
  const hasResults = Array.isArray(results) && results.length > 0;
  const roundLabel = String(event.stage || '').split('·')[0].trim();
  const winner = summary?.winner || null;
  const winnerTeam = summary?.winnerTeam || null;
  const status = detailStatus || event.status || null;
  const circuit = detailEvent || null;
  const circuitName = circuit?.circuit || event.circuit || null;
  const circuitMapUrl = circuit?.circuitMapUrl || null;
  const statBits = circuitStatBits(circuit, laps);

  const statusText = status === 'upcoming'
    ? `比赛尚未开始 · ${formatUpcomingLabel(event)}`
    : status === 'live' ? '进行中' : null;
  const sessionBits = [
    event.stage,
    hasResults ? (winner ? `冠军 ${winner}` : null) : null,
    hasResults ? winnerTeam : null,
    statusText,
  ].filter(Boolean);

  // Compact fallback for the brief window before /api/match-detail resolves.
  const fallbackMetaBits = (
    hasResults
      ? [event.circuit, roundLabel || event.stage, laps ? `${laps} 圈` : null]
      : [event.circuit, event.stage, laps ? `${laps} 圈` : null]
  ).filter(Boolean);

  return (
    <div className="vd-dp-f1">
      {circuit ? (
        <div className="vd-dp-f1-circuit">
          {circuitMapUrl && (
            <span className="vd-dp-f1-circuit-map">
              <img
                src={circuitMapUrl}
                alt={`${circuitName || 'F1'} 赛道图`}
                width={280}
                height={160}
                loading="lazy"
                onError={(e) => {
                  const map = e.currentTarget.closest('.vd-dp-f1-circuit-map');
                  if (map) map.style.display = 'none';
                }}
              />
            </span>
          )}
          <div className="vd-dp-f1-circuit-info">
            {circuitName && <div className="vd-dp-f1-circuit-title">{circuitName}</div>}
            {statBits.length > 0 && (
              <div className="vd-dp-f1-circuit-stats">{statBits.join(' · ')}</div>
            )}
            {sessionBits.length > 0 && (
              <div className="vd-dp-f1-meta">
                {sessionBits.map((bit, index) => (
                  <React.Fragment key={`${index}-${bit}`}>
                    {index > 0 && <span>·</span>}
                    <span>{bit}</span>
                  </React.Fragment>
                ))}
              </div>
            )}
          </div>
        </div>
      ) : (
        fallbackMetaBits.length > 0 && (
          <div className="vd-dp-f1-meta">
            {fallbackMetaBits.map((bit, index) => (
              <React.Fragment key={`${index}-${bit}`}>
                {index > 0 && <span>·</span>}
                <span>{bit}</span>
              </React.Fragment>
            ))}
          </div>
        )
      )}
    </div>
  );
}

export default DetailPanel;
