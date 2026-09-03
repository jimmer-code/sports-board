// SportsBoard metadata only. Live events are loaded from /api/schedule.

export const SPORTS = {
  nba: {
    key: 'nba', name: 'NBA 篮球', fullName: 'NBA 职业篮球',
    color: '#C8102E', accent: '#1D428A', icon: '🏀', surface: '硬木',
  },
  mlb: {
    key: 'mlb', name: 'MLB 棒球', fullName: '美国职业棒球大联盟',
    color: '#002D72', accent: '#BF0D3E', icon: '⚾', surface: '草地',
  },
  tennis: {
    key: 'tennis', name: '网球', fullName: '网球巡回赛',
    color: '#2A7F62', accent: '#D4AF37', icon: '🎾', surface: '草地',
    slams: {
      ao: { name: '澳网', short: 'AO', color: '#0095D5', surface: '硬地' },
      fo: { name: '法网', short: 'RG', color: '#C5413A', surface: '红土' },
      wim: { name: '温网', short: 'WIM', color: '#006633', surface: '草地' },
      uso: { name: '美网', short: 'USO', color: '#0033A0', surface: '硬地' },
    },
    tour: {
      atp1000: { name: 'ATP 1000', short: '1000', color: '#126E82', surface: '巡回赛' },
    },
  },
  f1: {
    key: 'f1', name: 'F1 赛车', fullName: '一级方程式',
    color: '#E10600', accent: '#FFFFFF', icon: '🏎', surface: '赛道',
  },
  nhl: {
    key: 'nhl', name: 'NHL 冰球', fullName: '北美职业冰球联盟',
    color: '#000000', accent: '#FFB81C', icon: '🏒', surface: '冰面',
  },
};

export const TEAMS = {
  nba: {
    BOS: { code: 'BOS', name: '凯尔特人', city: '波士顿', record: '58-24' },
    OKC: { code: 'OKC', name: '雷霆', city: '俄克拉荷马城', record: '61-21' },
  },
  mlb: {
    NYY: { code: 'NYY', name: '扬基', city: '纽约', record: '38-22' },
    LAD: { code: 'LAD', name: '道奇', city: '洛杉矶', record: '41-19' },
    HOU: { code: 'HOU', name: '太空人', city: '休斯敦', record: '36-24' },
    NYM: { code: 'NYM', name: '大都会', city: '纽约', record: '34-26' },
    PHI: { code: 'PHI', name: '费城人', city: '费城', record: '37-23' },
    ATL: { code: 'ATL', name: '勇士', city: '亚特兰大', record: '32-28' },
    BOS: { code: 'BOS', name: '红袜', city: '波士顿', record: '30-30' },
    STL: { code: 'STL', name: '红雀', city: '圣路易斯', record: '29-31' },
    CHC: { code: 'CHC', name: '小熊', city: '芝加哥', record: '33-27' },
  },
  tennis: {
    SIN: { code: 'SIN', name: '辛纳', country: '🇮🇹', rank: 1, tour: 'atp' },
    ALC: { code: 'ALC', name: '阿尔卡拉斯', country: '🇪🇸', rank: 2, tour: 'atp' },
    MED: { code: 'MED', name: '梅德韦杰夫', country: '🇷🇺', rank: 3, tour: 'atp' },
    ZVE: { code: 'ZVE', name: '兹维列夫', country: '🇩🇪', rank: 4, tour: 'atp' },
    RUI: { code: 'RUI', name: '鲁德', country: '🇳🇴', rank: 5, tour: 'atp' },
    SWI: { code: 'SWI', name: '斯瓦泰克', country: '🇵🇱', rank: 1, tour: 'wta' },
    SAB: { code: 'SAB', name: '萨巴伦卡', country: '🇧🇾', rank: 2, tour: 'wta' },
    RYB: { code: 'RYB', name: '莱巴金娜', country: '🇰🇿', rank: 3, tour: 'wta' },
    GAD: { code: 'GAD', name: '高芙', country: '🇺🇸', rank: 4, tour: 'wta' },
    KEI: { code: 'KEI', name: '佩古拉', country: '🇺🇸', rank: 5, tour: 'wta' },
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
    EDM: { code: 'EDM', name: '油人', city: '埃德蒙顿', record: '52-24' },
    FLA: { code: 'FLA', name: '美洲豹', city: '佛罗里达', record: '54-22' },
  },
};
