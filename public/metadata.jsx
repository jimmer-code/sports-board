// SportsBoard metadata only. Live events are loaded from /api/schedule.

const SPORTS = {
  nba: {
    key: 'nba', name: 'NBA', fullName: 'National Basketball Association',
    color: '#C8102E', accent: '#1D428A', icon: '🏀', surface: '硬木',
  },
  mlb: {
    key: 'mlb', name: 'MLB', fullName: 'Major League Baseball',
    color: '#002D72', accent: '#BF0D3E', icon: '⚾', surface: '草地',
  },
  wc: {
    key: 'wc', name: 'World Cup', fullName: 'FIFA World Cup 2026',
    color: '#8B1538', accent: '#D4AF37', icon: '⚽', surface: '草地',
  },
  tennis: {
    key: 'tennis', name: 'Grand Slam', fullName: '网球巡回赛',
    color: '#2A7F62', accent: '#D4AF37', icon: '🎾', surface: '草地',
    slams: {
      ao: { name: 'Australian Open', short: 'AO', color: '#0095D5', surface: '硬地' },
      fo: { name: 'Roland-Garros', short: 'RG', color: '#C5413A', surface: '红土' },
      wim: { name: 'Wimbledon', short: 'WIM', color: '#006633', surface: '草地' },
      uso: { name: 'US Open', short: 'USO', color: '#0033A0', surface: '硬地' },
    },
    tour: {
      stu: { name: 'Stuttgart Open', short: 'STU', color: '#FFC72C', surface: '草地室内', tour: 'ATP 250' },
      lib: { name: "Libema Open", short: 'LIB', color: '#2E7D32', surface: '草地', tour: 'ATP/WTA' },
      not: { name: 'Nottingham Open', short: 'NOT', color: '#7B2D8E', surface: '草地', tour: 'WTA 250' },
    },
  },
  f1: {
    key: 'f1', name: 'F1', fullName: 'Formula 1',
    color: '#E10600', accent: '#FFFFFF', icon: '🏎', surface: '赛道',
  },
  nhl: {
    key: 'nhl', name: 'NHL', fullName: 'National Hockey League',
    color: '#000000', accent: '#FFB81C', icon: '🏒', surface: '冰面',
  },
};

const TEAMS = {
  nba: {
    BOS: { code: 'BOS', name: 'Celtics', city: 'Boston', record: '58-24' },
    OKC: { code: 'OKC', name: 'Thunder', city: 'Oklahoma City', record: '61-21' },
  },
  mlb: {
    NYY: { code: 'NYY', name: 'Yankees', city: 'New York', record: '38-22' },
    LAD: { code: 'LAD', name: 'Dodgers', city: 'Los Angeles', record: '41-19' },
    HOU: { code: 'HOU', name: 'Astros', city: 'Houston', record: '36-24' },
    NYM: { code: 'NYM', name: 'Mets', city: 'New York', record: '34-26' },
    PHI: { code: 'PHI', name: 'Phillies', city: 'Philadelphia', record: '37-23' },
    ATL: { code: 'ATL', name: 'Braves', city: 'Atlanta', record: '32-28' },
    BOS: { code: 'BOS', name: 'Red Sox', city: 'Boston', record: '30-30' },
    STL: { code: 'STL', name: 'Cardinals', city: 'St. Louis', record: '29-31' },
    CHC: { code: 'CHC', name: 'Cubs', city: 'Chicago', record: '33-27' },
  },
  wc: {
    BRA: { code: 'BRA', name: 'Brazil', flag: '🇧🇷', group: 'A', rank: 5 },
    JPN: { code: 'JPN', name: 'Japan', flag: '🇯🇵', group: 'A', rank: 18 },
    ENG: { code: 'ENG', name: 'England', flag: '🏴', group: 'B', rank: 4 },
    SEN: { code: 'SEN', name: 'Senegal', flag: '🇸🇳', group: 'B', rank: 19 },
    FRA: { code: 'FRA', name: 'France', flag: '🇫🇷', group: 'C', rank: 2 },
    CAN: { code: 'CAN', name: 'Canada', flag: '🇨🇦', group: 'C', rank: 13 },
    ARG: { code: 'ARG', name: 'Argentina', flag: '🇦🇷', group: 'D', rank: 1 },
    MEX: { code: 'MEX', name: 'Mexico', flag: '🇲🇽', group: 'D', rank: 11 },
    ESP: { code: 'ESP', name: 'Spain', flag: '🇪🇸', group: 'E', rank: 8 },
    USA: { code: 'USA', name: 'USA', flag: '🇺🇸', group: 'E', rank: 12 },
  },
  tennis: {
    SIN: { code: 'SIN', name: 'Jannik Sinner', country: '🇮🇹', rank: 1, tour: 'atp' },
    ALC: { code: 'ALC', name: 'Carlos Alcaraz', country: '🇪🇸', rank: 2, tour: 'atp' },
    MED: { code: 'MED', name: 'Daniil Medvedev', country: '🇷🇺', rank: 3, tour: 'atp' },
    ZVE: { code: 'ZVE', name: 'Alexander Zverev', country: '🇩🇪', rank: 4, tour: 'atp' },
    RUI: { code: 'RUI', name: 'Casper Ruud', country: '🇳🇴', rank: 5, tour: 'atp' },
    SWI: { code: 'SWI', name: 'Iga Świątek', country: '🇵🇱', rank: 1, tour: 'wta' },
    SAB: { code: 'SAB', name: 'Aryna Sabalenka', country: '🇧🇾', rank: 2, tour: 'wta' },
    RYB: { code: 'RYB', name: 'Elena Rybakina', country: '🇰🇿', rank: 3, tour: 'wta' },
    GAD: { code: 'GAD', name: 'Coco Gauff', country: '🇺🇸', rank: 4, tour: 'wta' },
    KEI: { code: 'KEI', name: 'Jessica Pegula', country: '🇺🇸', rank: 5, tour: 'wta' },
  },
  f1: {
    VER: { code: 'VER', name: 'Verstappen', team: 'Red Bull', number: 1 },
    NOR: { code: 'NOR', name: 'Norris', team: 'McLaren', number: 4 },
    LEC: { code: 'LEC', name: 'Leclerc', team: 'Ferrari', number: 16 },
    PIA: { code: 'PIA', name: 'Piastri', team: 'McLaren', number: 81 },
    HAM: { code: 'HAM', name: 'Hamilton', team: 'Ferrari', number: 44 },
    RUS: { code: 'RUS', name: 'Russell', team: 'Mercedes', number: 63 },
  },
  nhl: {
    EDM: { code: 'EDM', name: 'Oilers', city: 'Edmonton', record: '52-24' },
    FLA: { code: 'FLA', name: 'Panthers', city: 'Florida', record: '54-22' },
  },
};

Object.assign(window, { SPORTS, TEAMS });
