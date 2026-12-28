"""Read a clip's people without rebuilding library-wide match suggestions."""
import json
from collections import defaultdict
from .transcript_health import active_speaker, voice_routes


def needs_enrollment(store):
    if not store.db.execute("SELECT 1 FROM meta WHERE key='unified_people_version'").fetchone():
        return True
    for kind,table in [('face','faces'),('voice','people')]:
        if store.db.execute('SELECT 1 FROM '+table+' t '
                            'LEFT JOIN unified_evidence e ON e.modality=? AND e.evidence_id=t.id '
                            'LEFT JOIN unified_evidence parent ON t.merged_into IS NOT NULL '
                            'AND parent.modality=e.modality AND parent.evidence_id=t.merged_into '
                            'WHERE e.person_id IS NULL OR e.person_id != parent.person_id LIMIT 1',(kind,)).fetchone():
            return True
    return False


def directory(store):
    _, roots = store._legacy_roots()
    people = store.unified_people(ensure=False, roots=roots)
    assignment = {(m['modality'], m['evidence_id']): p['id']
                  for p in people for m in p['members']}
    return people, roots, assignment


def review_people(store, catalog, *, content_id=None, person_id=None, summary=False,
                  matches=False, registry=None):
    if registry is None:
        store.ensure_unified_people()
        registry = directory(store)
    people, roots, assignment = registry
    summary = content_id is not None or (summary and person_id is None)
    # Older clients and offline snapshots need the complete projection.
    compare = not summary and (person_id is None or matches)
    known = {(a.get('content_id') or a['id']):voice_routes(a)
             for a in catalog.get('assets', [])}
    if content_id is not None:
        content_id = store.resolve_content(content_id)
    appearances = {}
    face_samples, voice_samples = defaultdict(list), defaultdict(list)
    counts = defaultdict(int)
    faces, voices = [], []

    def selection(kind, column):
        if content_id is not None:
            return ' WHERE content_id=?', (content_id,)
        if not compare and person_id is not None:
            # Include legacy merged evidence in the selected person's detail.
            ids = [eid for (modality, eid), root in roots.items()
                   if modality == kind and assignment[kind, root] == person_id]
            return ' WHERE '+column+' IN (SELECT value FROM json_each(?))', (json.dumps(ids),)
        return '', ()

    def appearance(pid, clip, when, flag):
        row = appearances.setdefault((pid,clip),dict(content_id=clip, visible=False, heard=False, seconds=when))
        row[flag] = True
        row['seconds'] = min(row['seconds'], when)

    where, args = selection('face', 'face_id')
    for r in store.db.execute('SELECT id,content_id,seconds,face_id,crop_ref,frame_ref,bbox FROM face_observations'
                              + where + ' ORDER BY quality DESC,created_at,id', args):
        clip = r['content_id']
        if clip not in known:
            continue
        face = roots['face', r['face_id']]
        pid = assignment['face', face]
        if compare:
            faces.append(dict(observation_id=r['id'], content_id=clip, seconds=r['seconds'],face_id=face))
        if person_id is not None and pid != person_id:
            continue
        appearance(pid, clip, r['seconds'], 'visible')
        if (not face_samples[pid] if summary else counts['face',face] < 4):
            face_samples[pid].append(dict(observation_id=r['id'], content_id=clip, seconds=r['seconds'],
                                         evidence_id=face, crop_ref=r['crop_ref'], frame_ref=r['frame_ref'],
                                         bbox=json.loads(r['bbox'])))
            counts['face',face] += 1

    where, args = selection('voice', 'person_id')
    for r in store.db.execute('SELECT id,content_id,start,end,person_id,local_speaker FROM observations'
                              + where + ('' if summary else ' ORDER BY quality DESC,end-start DESC,id'), args):
        clip = r['content_id']
        if clip not in known or not active_speaker(known[clip], r['local_speaker']):
            continue
        voice = roots['voice', r['person_id']]
        pid = assignment['voice', voice]
        if compare:
            voices.append(dict(observation_id=r['id'],content_id=clip,start=r['start'],end=r['end'],person_id=voice))
        if person_id is not None and pid != person_id:
            continue
        appearance(pid, clip, r['start'], 'heard')
        if not summary and counts['voice',voice] < 3:
            voice_samples[pid].append(dict(observation_id=r['id'],content_id=clip,start=r['start'],
                                           end=min(r['end'], r['start']+8),full_end=r['end'],evidence_id=voice))
            counts['voice',voice] += 1

    for manual in store.manual_person_assignments(content_id):
        pid, clip = manual['person_id'], manual['content_id']
        if clip not in known or (person_id is not None and person_id != pid):
            continue
        # A clip-level decision supplies no new playback timestamp.
        row = appearances.setdefault((pid,clip),dict(content_id=clip, visible=False, heard=False, seconds=0))
        row['manual'] = True

    seen = defaultdict(list)
    for (pid,_), row in appearances.items():
        seen[pid].append(row)
    result = [dict(p,face_samples=face_samples[p['id']],voice_samples=voice_samples[p['id']],
                   manual_contents=sorted(a['content_id'] for a in seen[p['id']] if a.get('manual')),
                   appearances=seen[p['id']]) for p in people
              if (content_id is None or p['id'] in seen) and (person_id is None or p['id']==person_id)]
    candidates = _matches(store,faces,voices,roots,assignment,person_id) if compare else []
    history = [dict(r,undone=bool(r['undone'])) for r in store.db.execute(
        'SELECT id,operation,reason,created_at,undone_by AS undone FROM unified_person_events ORDER BY created_at DESC LIMIT 30')]
    review = dict(people=result,candidates=candidates,history=history,edit_revision=store.edit_revision,summary=summary)
    if content_id is None and person_id is None:
        review['rejected_pairs'] = [list(row) for row in store.db.execute(
            'SELECT person_a, person_b FROM unified_person_rejections ORDER BY person_a, person_b')]
    return review


def _matches(store, faces, voices, roots, assignment, person_id):
    from .av_links import proposals
    candidates = []
    rejected = {(roots['face',r['face_id']],roots['voice',r['person_id']]) for r in store.db.execute(
        "SELECT face_id,person_id FROM av_link_feedback WHERE decision='rejected'")}
    for candidate in proposals({'face_observations':faces,'observations':voices}):
        face,voice = candidate['face_id'],candidate['person_id']
        a,b = assignment['face',face],assignment['voice',voice]
        if a == b or (face,voice) in rejected or (person_id is not None and person_id not in (a,b)):
            continue
        candidates.append(dict(candidate,subject_id=a,candidate_id=b,kind='cooccurrence',review_required=True))
    # Compare only the requested person's profiles with their peers.
    for modality,table,column in [('face','face_profiles','face_id'),('voice','profiles','person_id')]:
        groups = defaultdict(list)
        best = {}
        for r in store.db.execute('SELECT '+column+',model_revision,dimension,centroid FROM '+table):
            pid = assignment[modality,roots[modality,r[column]]]
            groups[r['model_revision'],r['dimension']].append((pid,r['centroid']))
        for profiles in groups.values():
            if person_id is not None and not any(pid==person_id for pid,_ in profiles):
                continue
            vectors = [(pid,json.loads(v)) for pid,v in profiles]
            for a,b,score in _similar_pairs(vectors,person_id):
                pair = tuple(sorted((a,b)))
                best[pair] = max(score,best.get(pair,-1))
        for (a,b),score in best.items():
            candidates.append(dict(subject_id=a,candidate_id=b,kind=modality+'_similarity',cosine=score,
                                   review_required=True,basis='Same-model '+modality+' embedding similarity; review required.'))
    different = {(r['person_a'],r['person_b']) for r in store.db.execute('SELECT * FROM unified_person_rejections')}
    return [c for c in candidates if tuple(sorted((c['subject_id'],c['candidate_id']))) not in different]


def _similar_pairs(vectors, person_id):
    # Use bounded blocks for large offline snapshots. Do not allocate an
    # entire N x N matrix, or import the numerical runtime for clip browsing.
    if len(vectors) >= 64:
        try:
            import numpy as np
        except ImportError:
            pass
        else:
            matrix = np.asarray([v for _,v in vectors], dtype=float)
            indices = [i for i,(pid,_) in enumerate(vectors) if person_id is None or pid == person_id]
            for start in range(0,len(indices),64):
                rows = indices[start:start+64]
                scores = matrix[rows] @ matrix.T
                for i,values in zip(rows,scores):
                    a = vectors[i][0]
                    for j in np.flatnonzero(values >= .4):
                        b = vectors[j][0]
                        if a != b and (person_id is not None or j > i):
                            yield a,b,float(values[j])
            return
    for i,(a,av) in enumerate(vectors):
        if person_id is not None and a != person_id:
            continue
        for b,bv in (vectors if person_id is not None else vectors[i+1:]):
            if a == b:
                continue
            score = sum(x*y for x,y in zip(av,bv))
            if score >= .4:
                yield a,b,score


def review_query(query):
    return dict(content_id=query.get('content_id',[None])[0],
                person_id=query.get('person_id',[None])[0],
                summary=query.get('summary')==['1'], matches=query.get('matches')==['1'])


def cached_review(snapshot, *, content_id=None,person_id=None,summary=False,matches=False):
    """Filter a read-only snapshot before copying or namespacing it."""
    people = snapshot['people']
    if content_id is not None or (summary and person_id is None):
        rows = []
        for p in people:
            appearances = p['appearances']
            if content_id is not None:
                appearances = [a for a in appearances if a['content_id']==content_id]
                if not appearances:
                    continue
            rows.append(dict(p,appearances=appearances,manual_contents=[a['content_id'] for a in appearances if a.get('manual')],face_samples=p['face_samples'][:1],voice_samples=[]))
        return dict(snapshot,people=rows,candidates=[],summary=True)
    if person_id is not None:
        candidates = [c for c in snapshot['candidates'] if person_id in
                      (c['subject_id'],c['candidate_id'])] if matches else []
        return dict(snapshot,people=[p for p in people if p['id']==person_id],
                    candidates=candidates,summary=False)
    return snapshot


def current_person_edit(store,path,payload):
    # A new observation or a tag on another clip needn't interrupt naming.
    # Compare the field as it was when the draft started, even if the list
    # has refreshed since. Structural changes keep their revision check.
    revision = payload.get('base_revision')
    if type(revision) is not int or not 0 <= revision <= store.edit_revision:
        return False
    if 'baseline' not in payload or path not in ('/api/people/name','/api/people/note'):
        return revision == store.edit_revision
    row = store.db.execute('''SELECT p.name,p.name_conflict,COALESCE(n.text,'') AS notes
                              FROM unified_people p LEFT JOIN unified_person_notes n ON n.person_id=p.id
                              WHERE p.id=? AND (EXISTS (SELECT 1 FROM unified_evidence WHERE person_id=p.id) OR EXISTS (SELECT 1 FROM manual_people WHERE person_id=p.id))''',
                           (payload.get('person_id'),)).fetchone()
    if not row:
        return False
    expected = (dict(name=row['name'],name_conflict=bool(row['name_conflict']))
                if path=='/api/people/name' else dict(notes=row['notes']))
    return payload['baseline'] == expected
