"""Face/voice co-occurrence proposals, never automatic identity claims."""
from collections import defaultdict
def proposals(state):
    pairs=defaultdict(list);face_totals=defaultdict(int);voice_totals=defaultdict(int);last={}
    faces=state['face_observations'];voices=state['observations']
    faces_by_clip=defaultdict(list);voices_by_clip=defaultdict(list)
    for f in faces:faces_by_clip[f['content_id']].append(f)
    for v in voices:voices_by_clip[v['content_id']].append(v)
    for f,visible,active in _windows(faces_by_clip,voices_by_clip):
        c=f['content_id'];t=f['seconds']
        ids={o['person_id'] for o in active}
        if len(visible)!=1 or len(ids)!=1:continue
        voice=next(iter(ids));key=(f['face_id'],voice,c)
        if t-last.get(key,-100)<10:continue
        if not any(o['start']<=t-.25 and o['end']>=t+.25 for o in active):continue
        last[key]=t;face_totals[f['face_id']]+=1;voice_totals[voice]+=1
        pairs[(f['face_id'],voice)].append({'content_id':c,'seconds':t,'start':max(0,t-2),'end':t+3,'face_observation_id':f['observation_id'],'voice_observation_ids':[o['observation_id'] for o in active]})
    counts=defaultdict(list)
    for (face,voice),windows in pairs.items():
        counts[face].append(len(windows))
    strongest={face:sorted(values+[0],reverse=True)[:2] for face,values in counts.items()}
    result=[]
    for (face,voice),windows in pairs.items():
        clips=len({w['content_id'] for w in windows});fs=len(windows)/face_totals[face];vs=len(windows)/voice_totals[voice]
        first,second=strongest[face]
        runner=second if len(windows)==first else first
        result.append({'face_id':face,'person_id':voice,'windows':windows[:5],'window_count':len(windows),'clip_count':clips,'face_consistency':fs,'voice_consistency':vs,
                       'strong_suggestion':len(windows)>=5 and clips>=3 and fs>=.8 and vs>=.8 and len(windows)-runner>=2,
                       'basis':'Repeated temporal co-occurrence, not verified lip sync or proof of identity.'})
    return sorted(result,key=lambda r:(-r['window_count'],-r['clip_count']))


def _windows(faces_by_clip,voices_by_clip):
    # Advance the overlap windows once per recording, even for long interviews.
    for clip in sorted(faces_by_clip):
        if not voices_by_clip.get(clip):
            continue
        faces = sorted(faces_by_clip[clip],key=lambda o:o['seconds'])
        voices = sorted(enumerate(voices_by_clip[clip]),key=lambda row:row[1]['start'])
        left = right = cursor = 0
        active = []
        for face in faces:
            t = face['seconds']
            while t - faces[left]['seconds'] >= .02:
                left += 1
            while right < len(faces) and faces[right]['seconds'] - t < .02:
                right += 1
            while cursor < len(voices) and voices[cursor][1]['start'] < t + .25:
                active.append(voices[cursor])
                cursor += 1
            active = [row for row in active if row[1]['end'] > t - .25]
            if active:
                visible = {o['face_id'] for o in faces[left:right]}
                # Preserve the sampler's preference order for equally valid windows.
                yield face,visible,[o for _,o in sorted(active)]
