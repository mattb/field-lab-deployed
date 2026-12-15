export function parseTime(value) {
  const parts = value.trim().split(':');
  if (parts.length > 3 || parts.some((part, i) =>
    !(i === parts.length - 1 ? /^\d+(?:\.\d{1,3})?$/ : /^\d+$/).test(part) ||
    (i > 0 && Number(part) >= 60))) {
    throw Error('Use seconds, mm:ss or hh:mm:ss.sss for both times.');
  }
  const seconds = parts.reduce((sum, part) => sum * 60 + Number(part), 0);
  if (!Number.isFinite(seconds)) throw Error('Enter a valid time.');
  return seconds;
}

export function playheadTime(seconds) {
  const ms = Math.floor(Math.max(seconds || 0, 0) * 1000);
  const pad = n => String(n).padStart(2, '0');
  return [Math.floor(ms / 3600000), Math.floor(ms / 60000) % 60, Math.floor(ms / 1000) % 60]
    .map(pad).join(':') + '.' + String(ms % 1000).padStart(3, '0');
}

export function folderClips(assets, asset) {
  const folder = entry => {
    const path = entry.original_relative_path || entry.relative_path;
    return path.slice(0, path.lastIndexOf('/') + 1);
  };
  const sort = new Intl.Collator(undefined, {numeric: true});
  return assets.filter(a => folder(a) === folder(asset) && a.available !== false)
    .sort((a, b) => sort.compare(a.name, b.name));
}
