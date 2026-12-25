// The checkbox identifies a particular later copy and the original the editor
// reviewed. Keep selection only while that entire pair is still available.
export function pairs(data) {
  const candidates = [];
  for (const group of data?.groups || []) {
    const original = group.copies.find(copy => copy.asset === group.keep);
    for (const copy of group.copies) {
      if (!copy.delete) continue;
      const pair = {asset:copy.asset, keep:group.keep, keep_path:original.path, digest:group.digest, path:copy.path, size:group.size};
      candidates.push({copy, original, pair, key:JSON.stringify([data.project, pair])});
    }
  }
  return candidates;
}

export function checkedPairs(data, previous) {
  const keys = pairs(data).map(row => row.key);
  // Only the initial list is selected by default. Even an empty selection
  // stays empty when a new card arrives or a request is interrupted.
  return new Set(previous == null ? keys : keys.filter(key => previous.has(key)));
}

export function deletion(data, selected) {
  return {action:'delete_selected', project:data.project, plan:data.plan,
    selected:selected.map(row=>row.copy.asset), pairs:selected.map(row=>row.pair)};
}

export function size(bytes) {
  if (bytes >= 1e9) return (bytes / 1e9).toFixed(2) + ' GB';
  if (bytes >= 1e6) return (bytes / 1e6).toFixed(2) + ' MB';
  return bytes.toLocaleString() + (bytes === 1 ? ' byte' : ' bytes');
}

export function deletionResult(result) {
  if (result?.removed == null) return 'Deletion couldn’t be confirmed. Check which copies remain before trying again.';
  if (!result.removed) return 'No copies deleted.';
  const freed = result.freed_bytes == null ? '' : ' Freed ' + size(result.freed_bytes) + '.';
  return 'Deleted ' + result.removed + (result.removed === 1 ? ' duplicate.' : ' duplicates.') + freed;
}
