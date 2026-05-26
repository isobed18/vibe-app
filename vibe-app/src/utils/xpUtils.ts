const LEVEL_THRESHOLDS = [
  0,
  0,
  100,
  250,
  500,
  1000,
  2000,
  3500,
  5500,
  8000,
  12000,
];

const MAX_LEVEL = LEVEL_THRESHOLDS.length - 1;

function calculateLevel(xp: number): number {
  let level = 1;
  for (let i = 1; i < LEVEL_THRESHOLDS.length; i += 1) {
    if (xp >= LEVEL_THRESHOLDS[i]) {
      level = i;
    } else {
      break;
    }
  }
  return Math.min(level, MAX_LEVEL);
}

export function xp_to_next_level_client(xp: number) {
  const currentLevel = calculateLevel(xp);

  if (currentLevel >= MAX_LEVEL) {
    return {
      currentXp: xp,
      currentLevel,
      nextLevel: null,
      xpNeeded: 0,
      progressPct: 100,
    };
  }

  const currentThreshold = LEVEL_THRESHOLDS[currentLevel];
  const nextThreshold = LEVEL_THRESHOLDS[currentLevel + 1];
  const progressPct = Math.round(((xp - currentThreshold) / (nextThreshold - currentThreshold)) * 1000) / 10;

  return {
    currentXp: xp,
    currentLevel,
    nextLevel: currentLevel + 1,
    xpNeeded: nextThreshold - xp,
    progressPct,
  };
}
