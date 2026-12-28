"""Versioned conservative grouping of face evidence, independent of embedding IDs."""
import json

POLICY_ID='face-repeat-support-v3'
MATCH_THRESHOLD=.65
MEMBER_FLOOR=.50
STRONG_PAIR=.62

def face_members(store,revision,dimension,*,frames=None):
    """All clean observations support a cluster; enrollment quotas do not hide poses."""
    members={}
    for row in store.db.execute('SELECT face_id,embedding,quality,content_id,seconds FROM face_observations WHERE model_revision=? AND dimension=?',(revision,dimension)):
        if row['quality']<.7:continue
        vector=json.loads(row['embedding'])
        if vector is not None:
            members.setdefault(row['face_id'],[]).append(vector)
            if frames is not None:
                frames.setdefault(row['face_id'],[]).append((row['content_id'],row['seconds']))
    return members

def complete_link(left,right,floor,*,peak=-1):
    # Streaming comparisons bound temporary memory even for a long project.
    # Normalization can amplify a centroid beyond every actual pair.
    strongest=-2
    for x in left:
        for y in right:
            similarity=sum(a*b for a,b in zip(x,y))
            if similarity<floor:return False
            strongest=max(strongest,similarity)
    return strongest>=peak

# Only for a second pass on unreviewed fragments from the same recording.
REPEAT_THRESHOLD=.58
REPEAT_FLOOR=.35

def repeat_support(left,right,members,frames):
    """A strong pair needs another supporting view. Copies of a still count once."""
    locations=frames.get(left,[])+frames.get(right,[])
    if len(locations)<3 or len({clip for clip,_ in locations})!=1:
        return False
    strongest=-1
    times=set()
    views=set()
    for i,x in enumerate(members[left]):
        for j,y in enumerate(members[right]):
            score=sum(a*b for a,b in zip(x,y))
            if score<REPEAT_FLOOR:return False
            if score>=.54:
                strongest=max(strongest,score)
                times.update((frames[left][i],frames[right][j]))
                views.update((tuple(x),tuple(y)))
    return strongest>=STRONG_PAIR and len(times)>=3 and len(views)>=3
