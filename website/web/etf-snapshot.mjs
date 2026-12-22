export function isSessionDate(value) {
  if (typeof value !== 'string' || !/^20\d{2}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(value + 'T00:00:00Z');
  return Number.isFinite(date.valueOf()) && date.toISOString().slice(0, 10) === value;
}

export function validateSnapshot(data, session) {
  if (!isSessionDate(session) || data?.session !== session || data.provider !== 'Fictional sample' ||
      data.basketSize !== 20 || data.threshold !== 10 ||
      (data.previousClose != null && !positive(data.previousClose))) return false;
  if (!Array.isArray(data.intraday) || data.intraday.length > 240 ||
      !Array.isArray(data.daily) || data.daily.length > 21 ||
      (!data.intraday.length && !data.daily.length)) return false;
  return ordered(data.intraday, row =>
    /^(?:09:[3-5]\d|10:[0-5]\d|11:(?:[0-2]\d|30)|1[34]:[0-5]\d|15:00)$/.test(row.label) &&
    nonnegative(row.turnover) && positive(row.index) &&
    nonnegative(row.cumulative) && nonnegative(row.average)
  ) && ordered(data.daily, row => isSessionDate(row.label) && row.label <= session &&
    nonnegative(row.turnover) && finite(row.flow)
  ) && (!data.daily.length || data.daily.at(-1).label === session);
}

function finite(value) {
  return Number.isFinite(value) && Math.abs(value) <= Number.MAX_SAFE_INTEGER;
}

function positive(value) {
  return finite(value) && value > 0;
}

function nonnegative(value) {
  return finite(value) && value >= 0;
}

function ordered(rows, valid) {
  return rows.every((row, i) => row && typeof row.label === 'string' &&
    valid(row) && (i === 0 || rows[i - 1].label < row.label));
}
