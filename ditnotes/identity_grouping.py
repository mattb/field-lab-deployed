"""Conservative regrouping of already-computed project identity embeddings."""
import json
from .features import features


def _reviewed_evidence(store, modality):
    # Regrouping permanently folds evidence clusters into each other. Keep
    # operator decisions intact, including the option to separate samples.
    return {row[0] for row in store.db.execute('''
        SELECT evidence_id FROM unified_evidence WHERE modality=? AND person_id IN (
            SELECT person_id FROM unified_evidence WHERE provenance IN
                ('operator_reviewed','operator_detached','legacy_operator_link')
            UNION SELECT person_id FROM unified_evidence JOIN unified_names USING(modality,evidence_id)
            UNION SELECT person_id FROM unified_person_notes
            UNION SELECT person_a FROM unified_person_rejections
            UNION SELECT person_b FROM unified_person_rejections
            UNION SELECT id FROM unified_people WHERE name_conflict=1
        )
    ''',(modality,))}


def _regroup_voices(store):
    counts={'face_merges':0,'voice_merges':0,'conflicts_skipped':0}
    if not features()['automatic_voice_grouping']:return counts
    reviewed=_reviewed_evidence(store,'voice')
    while True:
        names={e['id']:e.get('name') for e in store.people() if not e['merged_into']}
        profiles=[dict(r,vector=json.loads(r['centroid'])) for r in store.db.execute('SELECT * FROM profiles') if r['person_id'] in names]
        proposals=[]
        for a in profiles:
            choices=[]
            for b in profiles:
                if a['person_id']==b['person_id'] or a['model_revision']!=b['model_revision'] or a['dimension']!=b['dimension']:continue
                if names[a['person_id']] and names[b['person_id']] and names[a['person_id']]!=names[b['person_id']]:continue
                choices.append((sum(x*y for x,y in zip(a['vector'],b['vector'])),b['person_id']))
            choices.sort(reverse=True)
            if choices and choices[0][0]>=.82 and (len(choices)==1 or choices[0][0]-choices[1][0]>=.08):proposals.append((choices[0][0],a['person_id'],choices[0][1]))
        changed=False
        for value,a,b in sorted(proposals,reverse=True):
            if names[a]:a,b=b,a
            if names[a] or a in reviewed or (b in reviewed and not names[b]):continue
            try:
                store.merge_people(a,b,f'Automatic voice grouping; cosine {value:.4f}; generic threshold 0.82; distinct-identity margin 0.08')
                counts['voice_merges']+=1;changed=True;break
            except ValueError:counts['conflicts_skipped']+=1
        if not changed:return counts


def _regroup_faces(store):
    from itertools import combinations
    from .face_policy import POLICY_ID,face_members,complete_link,STRONG_PAIR
    from .face_policy import MATCH_THRESHOLD,MEMBER_FLOOR,REPEAT_THRESHOLD,REPEAT_FLOOR,repeat_support
    settings=features();threshold=float(settings['face_match_threshold']);floor=float(settings['face_cluster_min_similarity'])
    margin=float(settings['identity_match_margin']);named_threshold=float(settings['face_named_match_threshold'])
    if not all(-1<=v<=1 for v in (threshold,floor,named_threshold)) or not 0<=margin<=2:raise ValueError('Invalid face grouping policy')
    counts={'face_merges':0,'voice_merges':0,'conflicts_skipped':0}
    if not settings['automatic_face_grouping']:return counts
    reviewed=_reviewed_evidence(store,'face')
    while True:
        faces=[e for e in store.faces() if not e['merged_into']]
        names={e['id']:e.get('name') for e in faces}
        owners={e['id']:e.get('unified_person_id') or e['id'] for e in faces}
        namespaces={}
        for row in store.db.execute('SELECT * FROM face_profiles'):
            if row['face_id'] in names:namespaces.setdefault((row['model_revision'],row['dimension']),[]).append(dict(row,vector=json.loads(row['centroid'])))
        links={r['face_id']:store.canonical_person(r['person_id']) for r in store.db.execute('SELECT * FROM face_voice_links')}
        proposals=[]
        repeat_proposals=[]
        for namespace,profiles in namespaces.items():
            vectors={p['face_id']:p['vector'] for p in profiles};ids=sorted(vectors);frames={};members=face_members(store,*namespace,frames=frames)
            scores={tuple(sorted((a,b))):sum(x*y for x,y in zip(vectors[a],vectors[b])) for a,b in combinations(ids,2)}
            support={}
            def score(a,b):return scores[tuple(sorted((a,b)))]
            def compatible(a,b,minimum=floor,peak=-1):
                key=(minimum,peak,*sorted((a,b)))
                if key not in support:
                    support[key]=(
                        not (names[a] and names[b] and names[a]!=names[b])
                        and not (a in links and b in links and links[a]!=links[b])
                        and complete_link(members.get(a,[]),members.get(b,[]),minimum,peak=peak)
                        and not store.face_owners_contradict(a,b)
                    )
                return support[key]
            # Several profiles can belong to one reviewed person. Two
            # different people called Sam must still compete for a new face.
            for a in ids:
                if names[a] or a in reviewed:continue
                anchors={}
                for b in ids:
                    if not names[b]:continue
                    value=score(a,b);owner=owners[b]
                    if owner not in anchors or value>anchors[owner][0]:anchors[owner]=(value,b)
                ranked=sorted(anchors.values(),reverse=True)
                if not ranked:continue
                best,anchor=ranked[0]
                if best<named_threshold or (len(ranked)>1 and best-ranked[1][0]<margin):continue
                # An unnamed co-star can be a stronger match than the only
                # named person. Do not erase that ambiguity during regrouping.
                if any(rival!=a and not names[rival] and score(a,rival)>=best-margin
                       and store.face_owners_contradict(anchor,rival) for rival in ids):continue
                if compatible(a,anchor,peak=min(named_threshold,STRONG_PAIR)):
                    proposals.append((best,a,anchor,'named_anchor'))
            # Remove anonymous fragment competition only when the entire set of
            # near-tied rivals is mutually supported. Incompatible rivals cause
            # abstention from BOTH directions, rather than a reverse-edge bypass.
            near={a:{a} for a in ids}
            for a in ids:
                if len(ids)<2:continue
                best=max(score(a,b) for b in ids if b!=a)
                near[a].update(b for b in ids if b!=a and score(a,b)>=best-margin)
            for (a,b),value in scores.items():
                # Only anonymous groups may use the lower component threshold.
                if names[a] or names[b] or value<min(threshold,REPEAT_THRESHOLD) or b not in near[a] or a not in near[b]:continue
                component=near[a]|near[b]
                if value>=threshold and compatible(a,b,peak=min(threshold,STRONG_PAIR)) and all(compatible(x,y) for x,y in combinations(component,2)):
                    proposals.append((value,a,b,'supported_component'))
                    continue
                # Only use the default policy on anonymous fragments. All
                # nearby rivals must also be mutually compatible.
                if (threshold==MATCH_THRESHOLD and floor==MEMBER_FLOOR
                        and not component.intersection(reviewed) and not any(names[x] for x in component)
                        and repeat_support(a,b,members,frames)
                        and all(score(x,y)>=floor and compatible(x,y,REPEAT_FLOOR)
                                for x,y in combinations(component,2))):
                    repeat_proposals.append((value,a,b,'repeated_views'))
        changed=False
        for value,a,b,basis in sorted(proposals,reverse=True)+sorted(repeat_proposals,reverse=True):
            # New fragments can still join a reviewed named anchor. Never
            # collapse two reviewed groups or absorb a reviewed source.
            if a in reviewed or (b in reviewed and not names[b]):continue
            try:
                applied_threshold=named_threshold if basis=='named_anchor' else threshold
                applied_floor=floor
                if basis=='repeated_views':
                    applied_threshold,applied_floor=REPEAT_THRESHOLD,REPEAT_FLOOR
                store.merge_faces(a,b,f'Automatic face grouping; policy {POLICY_ID}; basis {basis}; cosine {value:.4f}; centroid threshold {applied_threshold}; complete-link member floor {applied_floor}; distinct-identity margin {margin}')
                counts['face_merges']+=1;changed=True;break
            except ValueError:counts['conflicts_skipped']+=1
        if not changed:return counts


def regroup(store, *, kinds=('face','voice')):
    """Group selected identity domains; face-only maintenance never edits voices."""
    kinds=tuple(kinds)
    if not kinds or len(set(kinds))!=len(kinds) or any(k not in ('face','voice') for k in kinds):raise ValueError('Choose face and/or voice grouping kinds')
    counts=_regroup_voices(store) if 'voice' in kinds else {'face_merges':0,'voice_merges':0,'conflicts_skipped':0}
    if 'face' in kinds:
        for key,value in _regroup_faces(store).items():counts[key]+=value
    return counts
