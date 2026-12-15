function folded(text) {
  return text.trim().normalize('NFKD').replace(/\p{M}/gu,'').toLowerCase();
}

// Suggestions are individual people, even when their names are identical.
// Retain the selected identity as the first ID for the combine-many API.
export function matchingPeople(people, query, selected) {
  const term = folded(query);
  if (!term || selected.length >= 200) return [];
  const excluded = new Set(selected);
  return people.filter(p => p.name && !p.name_conflict && !excluded.has(p.id)
    && folded(p.name).includes(term))
    .sort((a,b) => folded(a.name).indexOf(term) - folded(b.name).indexOf(term)
      || a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
}

export function combineWith(target, selected) {
  return {person_ids:[target.id,...selected], name:target.name};
}
