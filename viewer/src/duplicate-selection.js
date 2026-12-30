// The checkbox identifies a particular later copy and the original the editor
// reviewed. Keep selection only while that entire pair is still available.
export function pairs(data) {
  const candidates = [];
  for (const group of data?.groups || []) {
    const original = group.copies.find(copy => copy.asset === group.keep);
    for (const copy of group.copies) {
      if (!copy.delete) continue;
      const pair = {asset:copy.asset, keep:group.keep, keep_path:original.path, digest:group.digest, path:copy.path, size:group.size};
      candidates.push({copy,original,pair,category:group.category||'recording',disk:!!group.category,
        key:JSON.stringify([data.project,group.category,pair])});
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

// A recording checkbox also controls its equivalent camera preview. The
// preview has its own checkbox so the editor can keep it independently.
export function changeSelection(rows, previous, targets) {
  const next=new Set(previous);
  const add=targets.some(row=>!next.has(row.key));
  const parents=new Set(targets.filter(r=>r.category==='recording').map(r=>r.copy.asset));
  const change=row=>add?next.add(row.key):next.delete(row.key);
  for(const row of targets)change(row);
  for(const row of rows)if(row.category==='preview'&&parents.has(row.copy.parent))change(row);
  return next;
}

// Catalog updates arrive throughout an ingest. Keep the last disk check
// without repeatedly scanning the whole drive or counting a new import twice.
export function mergeIndexed(current,quick) {
  if(!current||current.project!==quick.project)return quick;
  const indexed=new Set(quick.groups.flatMap(g=>g.copies.map(c=>c.path)));
  const extras=current.groups.filter(g=>g.category).map(g=>({
    ...g,copies:g.copies.filter(c=>!c.delete||!indexed.has(c.path))
  })).filter(g=>g.copies.some(c=>c.delete));
  return {...quick,groups:[...quick.groups,...extras]};
}

export function deletion(data, selected) {
  return {action:'delete_selected', project:data.project, plan:data.plan,
    ...(selected.some(row=>row.disk)?{disk:true}:{}),
    selected:selected.map(row=>row.copy.asset), pairs:selected.map(row=>row.pair)};
}

export function size(bytes) {
  if (bytes >= 1e9) return (bytes / 1e9).toFixed(2) + ' GB';
  if (bytes >= 1e6) return (bytes / 1e6).toFixed(2) + ' MB';
  return bytes.toLocaleString() + (bytes === 1 ? ' byte' : ' bytes');
}

export function deletionResult(result,mixed=false) {
  if (result?.removed == null) return 'Deletion couldn’t be confirmed. Check which copies remain before trying again.';
  if (!result.removed) return 'No copies deleted.';
  const freed = !result.freed_bytes ? '' : ' Freed ' + size(result.freed_bytes) + '.';
  if(mixed)return 'Deleted '+result.removed+(result.removed===1?' file.':' files.')+freed;
  return 'Deleted ' + result.removed + (result.removed === 1 ? ' duplicate.' : ' duplicates.') + freed;
}
