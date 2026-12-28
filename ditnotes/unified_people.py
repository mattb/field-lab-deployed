"""Additive person registry. Modality clusters remain intact as independent evidence.

Migration never deduces identity from equal names or co-occurrence. Legacy links
are imported once. All assignment edits retain before/after history for undo.
"""
import json,time,uuid

class UnifiedPeopleMixin:
 def _init_unified_people(self):
  # Individual statements do not implicitly commit a caller's transaction.
  for statement in (
   'CREATE INDEX IF NOT EXISTS faces_by_identity ON face_observations(face_id)',
   'CREATE INDEX IF NOT EXISTS voices_by_identity ON observations(person_id)',
   'CREATE TABLE IF NOT EXISTS unified_person_rejections(person_a TEXT NOT NULL,person_b TEXT NOT NULL,rejected_at REAL NOT NULL,PRIMARY KEY(person_a,person_b))',
   'CREATE TABLE IF NOT EXISTS unified_person_notes(person_id TEXT PRIMARY KEY,text TEXT NOT NULL,updated_at REAL NOT NULL)',
   'CREATE TABLE IF NOT EXISTS unified_people(id TEXT PRIMARY KEY,name TEXT,created_at REAL NOT NULL,name_conflict INTEGER NOT NULL DEFAULT 0)',
   # Keep the original identity on each clip. A merge changes only its
   # owner, so undo preserves later removals and duplicate consolidation.
   'CREATE TABLE IF NOT EXISTS manual_people(origin TEXT PRIMARY KEY REFERENCES unified_people(id),person_id TEXT NOT NULL REFERENCES unified_people(id))',
   'CREATE INDEX IF NOT EXISTS manual_by_person ON manual_people(person_id)',
   'CREATE TABLE IF NOT EXISTS manual_clip_people(content_id TEXT NOT NULL,origin TEXT NOT NULL REFERENCES manual_people(origin),PRIMARY KEY(content_id,origin))',
   'CREATE VIEW IF NOT EXISTS manual_person_assignments AS SELECT DISTINCT content_id,person_id FROM manual_clip_people JOIN manual_people USING(origin)',
   '''CREATE TABLE IF NOT EXISTS unified_evidence(modality TEXT NOT NULL CHECK(modality IN ('face','voice')),evidence_id TEXT NOT NULL,person_id TEXT NOT NULL,provenance TEXT NOT NULL,assigned_at REAL NOT NULL,PRIMARY KEY(modality,evidence_id),FOREIGN KEY(person_id) REFERENCES unified_people(id))''',
   'CREATE INDEX IF NOT EXISTS evidence_by_person ON unified_evidence(person_id)',
   '''CREATE TABLE IF NOT EXISTS unified_names(modality TEXT NOT NULL,evidence_id TEXT NOT NULL,name TEXT NOT NULL,created_at REAL NOT NULL,PRIMARY KEY(modality,evidence_id,name))''',
   '''CREATE TABLE IF NOT EXISTS unified_person_events(id TEXT PRIMARY KEY,operation TEXT NOT NULL,reason TEXT NOT NULL,before_state TEXT NOT NULL,after_state TEXT NOT NULL,created_at REAL NOT NULL,undone_by TEXT)'''):
   self.db.execute(statement)
 def _human_id(self,modality,evidence_id):
  return 'human_'+uuid.uuid5(uuid.NAMESPACE_URL,self.project_id+'\0'+modality+'\0'+evidence_id).hex
 def _legacy_roots(self):
  rows={kind:{r['id']:dict(r) for r in self.db.execute('SELECT * FROM '+table)} for kind,table in [('face','faces'),('voice','people')]}
  roots={}
  for kind,entities in rows.items():
   for key in entities:
    current=key;seen=set()
    while entities[current]['merged_into']:
     if current in seen:raise ValueError('Legacy identity merge cycle')
     seen.add(current);current=entities[current]['merged_into']
    roots[kind,key]=current
  return rows,roots
 def ensure_unified_people(self):
  from .project_store import _json
  with self._transaction():
   first=not self.db.execute("SELECT 1 FROM meta WHERE key='unified_people_version'").fetchone()
   rows,roots=self._legacy_roots();now=time.time();added=0
   for kind,entities in rows.items():
    for key,entity in entities.items():
     if key!=roots[kind,key]:continue
     if self.db.execute('SELECT 1 FROM unified_evidence WHERE modality=? AND evidence_id=?',(kind,key)).fetchone():continue
     person=self._human_id(kind,key)
     self.db.execute('INSERT OR IGNORE INTO unified_people VALUES(?,?,?,0)',(person,entity['name'],entity['created_at']))
     self.db.execute('INSERT INTO unified_evidence VALUES(?,?,?,?,?)',(kind,key,person,'legacy_identity',now));added+=1
   # All historic aliases, including merged groups, remain available for review.
   for kind,entities in rows.items():
    for key,entity in entities.items():
     if entity['name']:
      self.db.execute('INSERT OR IGNORE INTO unified_names VALUES(?,?,?,?)',(kind,key,entity['name'],entity['created_at']))
     root=roots[kind,key]
     if key!=root:
      target=self.db.execute('SELECT person_id FROM unified_evidence WHERE modality=? AND evidence_id=?',(kind,root)).fetchone()[0]
      previous=self.db.execute('SELECT person_id FROM unified_evidence WHERE modality=? AND evidence_id=?',(kind,key)).fetchone()
      self.db.execute('INSERT OR REPLACE INTO unified_evidence VALUES(?,?,?,?,?)',(kind,key,target,'legacy_merge',now)) if not previous or previous[0]!=target else None
   if first:
    # Historic operator links are assertions, not clustering suggestions. Consume
    # them only here; replay must never undo a later operator detach.
    for link in self.db.execute('SELECT * FROM face_voice_links ORDER BY linked_at,face_id').fetchall():
     face=roots['face',link['face_id']];voice=roots['voice',link['person_id']]
     a=self.db.execute("SELECT person_id FROM unified_evidence WHERE modality='face' AND evidence_id=?",(face,)).fetchone()[0]
     b=self.db.execute("SELECT person_id FROM unified_evidence WHERE modality='voice' AND evidence_id=?",(voice,)).fetchone()[0]
     if a!=b:self.db.execute('UPDATE unified_evidence SET person_id=?,provenance=?,assigned_at=? WHERE person_id=?',(b,'legacy_operator_link',link['linked_at'],a))
    for row in self.db.execute('SELECT id FROM unified_people').fetchall():
     labels=set()
     for m in self.db.execute('SELECT modality,evidence_id FROM unified_evidence WHERE person_id=?',(row[0],)):
      if roots[m['modality'],m['evidence_id']]!=m['evidence_id']:continue
      name=rows[m['modality']][m['evidence_id']]['name']
      if name:labels.add(name)
     self.db.execute('UPDATE unified_people SET name=?,name_conflict=? WHERE id=?',(next(iter(labels)) if len(labels)==1 else None,int(len(labels)>1),row[0]))
    decisions=[('face',r['face_a'],'face',r['face_b'],r['created_at']) for r in self.db.execute("SELECT * FROM face_feedback WHERE decision='different'")]
    decisions += [('face',r['face_id'],'voice',r['person_id'],r['created_at']) for r in self.db.execute("SELECT * FROM av_link_feedback WHERE decision='rejected'")]
    for ka,a,kb,b,when in decisions:
     if (ka,a) not in roots or (kb,b) not in roots:continue
     pa=self.db.execute('SELECT person_id FROM unified_evidence WHERE modality=? AND evidence_id=?',(ka,roots[ka,a])).fetchone()[0]
     pb=self.db.execute('SELECT person_id FROM unified_evidence WHERE modality=? AND evidence_id=?',(kb,roots[kb,b])).fetchone()[0]
     if pa!=pb:
      pa,pb=sorted((pa,pb));self.db.execute('INSERT OR IGNORE INTO unified_person_rejections VALUES(?,?,?)',(pa,pb,when))
    self.db.execute("INSERT INTO meta VALUES('unified_people_version','1')")
    self._audit('unified_people_migrated',{'version':1,'new_evidence':added,'legacy_data_preserved':True})
   elif added:self._audit('unified_people_enrolled',{'new_evidence':added})
  return {'version':1,'new_evidence':added,'migrated':first}
 def person_for_evidence(self,modality,evidence_id):
  if modality not in ('face','voice'):raise ValueError('Unknown identity modality')
  self.ensure_unified_people()
  evidence_id=self.canonical_face(evidence_id) if modality=='face' else self.canonical_person(evidence_id)
  row=self.db.execute('SELECT person_id FROM unified_evidence WHERE modality=? AND evidence_id=?',(modality,evidence_id)).fetchone()
  if not row:raise KeyError(evidence_id)
  return row[0]
 def unified_people(self,ensure=True,*,roots=None):
  if ensure:self.ensure_unified_people()
  if roots is None:_,roots=self._legacy_roots()
  result=[]
  members={r[0]:[] for r in self.db.execute('SELECT person_id FROM manual_people')};names={}
  for m in self.db.execute('SELECT * FROM unified_evidence ORDER BY modality,evidence_id'):
   if roots[m['modality'],m['evidence_id']]==m['evidence_id']:members.setdefault(m['person_id'],[]).append(dict(m))
  for alias in self.db.execute('''SELECT n.*,e.person_id FROM unified_names n
       JOIN unified_evidence e USING(modality,evidence_id)
       ORDER BY n.created_at,n.modality,n.evidence_id'''):
   item=dict(alias);owner=item.pop('person_id')
   names.setdefault(owner,[]).append(item)
  for alias in self.db.execute("SELECT n.*,m.person_id FROM unified_names n JOIN manual_people m ON n.evidence_id=m.origin WHERE modality='manual' ORDER BY n.created_at,n.evidence_id"):
   item=dict(alias);owner=item.pop('person_id')
   names.setdefault(owner,[]).append(item)
  for person in self.db.execute('''SELECT p.*,COALESCE(n.text,'') AS notes FROM unified_people p
       LEFT JOIN unified_person_notes n ON n.person_id=p.id ORDER BY p.created_at,p.id'''):
   if person['id'] not in members:continue
   result.append(dict(person,identity_basis='person',name_conflict=bool(person['name_conflict']),members=members[person['id']],aliases=names.get(person['id'],[])))
  return result
 def unified_identity(self,modality,evidence_id):
  """Read effective names without triggering a migration from legacy callers."""
  row=self.db.execute('SELECT p.id,p.name,p.name_conflict FROM unified_evidence e JOIN unified_people p ON p.id=e.person_id WHERE e.modality=? AND e.evidence_id=?',(modality,evidence_id)).fetchone()
  return dict(row) if row else None
 def _unified_snapshot(self):
  return {table:[dict(r) for r in self.db.execute('SELECT * FROM '+table+' ORDER BY '+order)] for table,order in [('unified_people','id'),('manual_people','origin'),('unified_evidence','modality,evidence_id'),('unified_person_rejections','person_a,person_b'),('unified_person_notes','person_id')]}
 def _person_event(self,operation,reason,before):
  from .project_store import _id,_json
  event=_id('personedit');after=self._unified_snapshot()
  self.db.execute('INSERT INTO unified_person_events VALUES(?,?,?,?,?,?,NULL)',(event,operation,reason,_json(before),_json(after),time.time()))
  self._audit(operation,{'event_id':event,'reason':reason})
  return {'event_id':event}
 def _check_unified_person(self,person_id):
  if not isinstance(person_id,str) or not self.db.execute('SELECT 1 FROM unified_people WHERE id=?',(person_id,)).fetchone():raise ValueError('Unknown person')
 def manual_person_assignments(self,content_id=None):
  query='SELECT content_id,person_id FROM manual_person_assignments'
  args=()
  if content_id is not None:
   query+=' WHERE content_id=?';args=(self.resolve_content(content_id),)
  return [dict(row) for row in self.db.execute(query+' ORDER BY content_id,person_id',args)]
 def assign_clip_person(self,content_id,person_id=None,*,name=None,create_new=False):
  from .project_store import _id,_text
  if type(create_new) is not bool or (create_new and name is None):raise ValueError('Enter the new person’s name')
  if (person_id is None)==(name is None):raise ValueError('Choose a person or enter a name')
  with self._transaction():
   content_id=self.resolve_content(_text(content_id))
   from .people_api import needs_enrollment
   if needs_enrollment(self):self.ensure_unified_people()
   named='''SELECT id,name FROM unified_people p WHERE name IS NOT NULL AND name_conflict=0
     AND (EXISTS (SELECT 1 FROM unified_evidence WHERE person_id=p.id)
          OR EXISTS (SELECT 1 FROM manual_people WHERE person_id=p.id))'''
   if name is not None:
    name=' '.join(_text(name,200).split())
    matches=[] if create_new else [p['id'] for p in self.db.execute(named) if ' '.join(p['name'].split()).casefold()==name.casefold()]
    if len(matches)>1:raise ValueError('Several people have this name. Choose one from the list.')
    if matches:person_id=matches[0]
    else:
     person_id=_id('human')
     self.db.execute('INSERT INTO unified_people VALUES(?,?,?,0)',(person_id,name,time.time()))
   elif not isinstance(person_id,str) or not self.db.execute(named+' AND p.id=?',(person_id,)).fetchone():
    raise ValueError('Choose a named person from the list.')
   if not self.db.execute('SELECT 1 FROM manual_person_assignments WHERE content_id=? AND person_id=?',(content_id,person_id)).fetchone():
    self.db.execute('INSERT OR IGNORE INTO manual_people VALUES(?,?)',(person_id,person_id))
    self.db.execute('INSERT INTO manual_clip_people VALUES(?,?)',(content_id,person_id))
    self._audit('clip_person_assigned',dict(content_id=content_id,person_id=person_id))
   return dict(saved=True,content_id=content_id,person_id=person_id,revision=self.edit_revision)
 def unassign_clip_person(self,content_id,person_id):
  from .project_store import _text
  with self._transaction():
   content_id=self.resolve_content(_text(content_id))
   self._check_unified_person(person_id)
   if not self.db.execute('SELECT 1 FROM unified_evidence WHERE person_id=? UNION ALL SELECT 1 FROM manual_people WHERE person_id=?',(person_id,person_id)).fetchone():
    raise ValueError('This person was combined. Review the clip again.')
   removed=self.db.execute('DELETE FROM manual_clip_people WHERE content_id=? AND origin IN (SELECT origin FROM manual_people WHERE person_id=?)',(content_id,person_id))
   if removed.rowcount:self._audit('clip_person_unassigned',dict(content_id=content_id,person_id=person_id))
   return dict(saved=True,content_id=content_id,person_id=person_id,revision=self.edit_revision)
 def _remember_unified_name(self,person_id,name):
  if not name:return
  for m in self.db.execute("SELECT modality,evidence_id FROM unified_evidence WHERE person_id=? UNION ALL SELECT 'manual',origin FROM manual_people WHERE person_id=? AND NOT EXISTS (SELECT 1 FROM unified_evidence WHERE person_id=?)",(person_id,person_id,person_id)).fetchall():
   self.db.execute('INSERT OR IGNORE INTO unified_names VALUES(?,?,?,?)',(m['modality'],m['evidence_id'],name,time.time()))
 def rename_unified_person(self,person_id,name):
  from .project_store import _text
  name=_text(name,200) if name is not None else None
  self.ensure_unified_people()
  with self._transaction():
   self._check_unified_person(person_id);before=self._unified_snapshot()
   previous=self.db.execute('SELECT name FROM unified_people WHERE id=?',(person_id,)).fetchone()[0]
   self._remember_unified_name(person_id,previous);self._remember_unified_name(person_id,name)
   self.db.execute('UPDATE unified_people SET name=?,name_conflict=0 WHERE id=?',(name,person_id))
   return {'person_id':person_id,**self._person_event('unified_person_named','Operator named person',before)}
 def note_unified_person(self,person_id,text):
  if not isinstance(text,str) or len(text)>20000:raise ValueError('Invalid person notes')
  self.ensure_unified_people()
  with self._transaction():
   self._check_unified_person(person_id);before=self._unified_snapshot()
   self.db.execute('INSERT OR REPLACE INTO unified_person_notes VALUES(?,?,?)',(person_id,text.strip(),time.time()))
   return {'person_id':person_id,**self._person_event('unified_person_noted','Operator updated person notes',before)}
 def reject_person_pair(self,a,b):
  self.ensure_unified_people()
  with self._transaction():
   self._check_unified_person(a);self._check_unified_person(b)
   if a==b:raise ValueError('Choose two different people')
   before=self._unified_snapshot();a,b=sorted((a,b))
   self.db.execute('INSERT OR REPLACE INTO unified_person_rejections VALUES(?,?,?)',(a,b,time.time()))
   return self._person_event('unified_people_kept_separate','Operator reviewed different people',before)
 def combine_people(self,ids,name):
  from .project_store import _text
  if not isinstance(ids,list) or not 2<=len(ids)<=200 or len(set(ids))!=len(ids):
   raise ValueError('Select 2 to 200 distinct people')
  name=_text(name,200)
  self.ensure_unified_people()
  with self._transaction():
   for pid in ids:
    self._check_unified_person(pid)
    if not self.db.execute('SELECT 1 FROM unified_evidence WHERE person_id=? UNION ALL SELECT 1 FROM manual_people WHERE person_id=?',(pid,pid)).fetchone():
     raise ValueError('A selected person changed. Refresh the selection.')
   before=self._unified_snapshot()
   for source in ids[1:]:
    self._combine_pair(source,ids[0],name)
   return {'person_id':ids[0],**self._person_event('unified_people_combined','Operator combined selected people',before)}
 def merge_unified_people(self,source_id,target_id,reason,chosen_name=None):
  from .project_store import _text
  reason=_text(reason,1000);self.ensure_unified_people()
  with self._transaction():
   self._check_unified_person(source_id);self._check_unified_person(target_id)
   if source_id==target_id:raise ValueError('Choose two different people')
   before=self._unified_snapshot()
   self._combine_pair(source_id,target_id,chosen_name)
   return {'person_id':target_id,**self._person_event('unified_people_combined',reason,before)}
 def _combine_pair(self,source_id,target_id,chosen_name):
   from .project_store import _text
   people=self.db.execute('SELECT id,name,name_conflict FROM unified_people WHERE id IN (?,?)',(source_id,target_id)).fetchall()
   names={row['name'] for row in people if row['name']}
   for row in people:self._remember_unified_name(row['id'],row['name'])
   # A prior disagreement has no display name. New evidence cannot settle it.
   conflict=len(names)>1 or any(row['name_conflict'] for row in people)
   if chosen_name is not None:chosen_name=_text(chosen_name,200);conflict=False
   elif not conflict and names:chosen_name=next(iter(names))
   for r in self.db.execute('SELECT * FROM unified_person_rejections WHERE person_a=? OR person_b=?',(source_id,source_id)).fetchall():
    self.db.execute('DELETE FROM unified_person_rejections WHERE person_a=? AND person_b=?',(r['person_a'],r['person_b']))
    a,b=sorted(target_id if p==source_id else p for p in (r['person_a'],r['person_b']))
    if a!=b:self.db.execute('INSERT OR IGNORE INTO unified_person_rejections VALUES(?,?,?)',(a,b,r['rejected_at']))
   source_note=self.db.execute('SELECT text FROM unified_person_notes WHERE person_id=?',(source_id,)).fetchone()
   target_note=self.db.execute('SELECT text FROM unified_person_notes WHERE person_id=?',(target_id,)).fetchone()
   if source_note:
    combined='\n\n'.join(x for x in [(target_note or [''])[0],source_note[0]] if x)
    self.db.execute('INSERT OR REPLACE INTO unified_person_notes VALUES(?,?,?)',(target_id,combined,time.time()))
   self.db.execute('UPDATE unified_evidence SET person_id=?,provenance=?,assigned_at=? WHERE person_id=?',(target_id,'operator_reviewed',time.time(),source_id))
   self.db.execute('UPDATE manual_people SET person_id=? WHERE person_id=?',(target_id,source_id))
   self._remember_unified_name(target_id,chosen_name)
   self.db.execute('UPDATE unified_people SET name=?,name_conflict=? WHERE id=?',(chosen_name,int(conflict),target_id))
 def detach_person_evidence(self,person_id,modality,evidence_id,reason):
  from .project_store import _id,_text
  reason=_text(reason,1000);self.ensure_unified_people()
  if modality not in ('face','voice'):raise ValueError('Unknown identity modality')
  with self._transaction():
   self._check_unified_person(person_id)
   row=self.db.execute('SELECT person_id FROM unified_evidence WHERE modality=? AND evidence_id=?',(modality,evidence_id)).fetchone()
   if not row or row[0]!=person_id:raise ValueError('Evidence no longer belongs to this person')
   _,roots=self._legacy_roots();root=roots[modality,evidence_id]
   if root!=evidence_id:raise ValueError('Separate the active evidence group')
   before=self._unified_snapshot();new=_id('human')
   self.db.execute('INSERT INTO unified_people VALUES(?,NULL,?,0)',(new,time.time()))
   for kind,key in roots:
    if kind==modality and roots[kind,key]==root:self.db.execute('UPDATE unified_evidence SET person_id=?,provenance=?,assigned_at=? WHERE modality=? AND evidence_id=?',(new,'operator_detached',time.time(),kind,key))
   return {'person_id':new,**self._person_event('unified_evidence_detached',reason,before)}
 @staticmethod
 def _affected_people(table,row):
  if table=='unified_people':return (row['id'],)
  if table=='manual_people':return (row['origin'],row['person_id'])
  if table=='unified_person_rejections':return (row['person_a'],row['person_b'])
  return (row['person_id'],)
 def undo_person_edit(self,event_id):
  from .project_store import _json
  self.ensure_unified_people()
  with self._transaction():
   event=self.db.execute('SELECT * FROM unified_person_events WHERE id=?',(event_id,)).fetchone()
   if not event:raise ValueError('Unknown person edit')
   if event['undone_by']:raise ValueError('This edit was already undone')
   current=self._unified_snapshot()
   before=json.loads(event['before_state'])
   after=json.loads(event['after_state'])
   # Old events also store complete snapshots. Only undo the affected people.
   keys={'manual_people':('origin',),'unified_people':('id',),'unified_evidence':('modality','evidence_id'),
         'unified_person_rejections':('person_a','person_b'),'unified_person_notes':('person_id',)}
   participants=set()
   changes={}
   for table,fields in keys.items():
    def index(snapshot):
     return {tuple(row[k] for k in fields):row for row in snapshot.get(table,[])}
    old,new=index(before),index(after)
    changed={key for key in old.keys()|new.keys() if old.get(key)!=new.get(key)}
    changes[table]=(old,changed)
    for key in changed:
     for row in (old.get(key),new.get(key)):
      if row:
       participants.update(self._affected_people(table,row))
   # A first clip assignment to an existing detected identity adds a
   # self-reference. It can stay in place while undoing an earlier merge.
   prior_people={r['person_id'] for r in before['unified_evidence']}
   prior_origins={r['origin'] for r in after.get('manual_people',[])}
   for table in keys:
    def affected(snapshot):
     rows=[row for row in snapshot.get(table,[]) if participants.intersection(self._affected_people(table,row))]
     if table=='manual_people':
      rows=[r for r in rows if r['origin']!=r['person_id'] or r['origin'] in prior_origins or r['origin'] not in prior_people]
     return rows
    if affected(current)!=affected(after):
     raise ValueError('People changed after this edit. Review before undoing.')
   for table,fields in keys.items():
    old,changed=changes[table]
    where=' AND '.join(k+'=?' for k in fields)
    for key in changed:
     if table=='unified_people':
      # Keep newly created identities as empty historical rows.
      if key in old:
       row=old[key]
       self.db.execute('UPDATE unified_people SET name=?,created_at=?,name_conflict=? WHERE id=?',
                       (row['name'],row['created_at'],row['name_conflict'],row['id']))
     elif table=='manual_people':
      self.db.execute('UPDATE manual_people SET person_id=? WHERE origin=?',(old[key]['person_id'],key[0]))
     else:
      self.db.execute('DELETE FROM '+table+' WHERE '+where,key)
    if table not in ('unified_people','manual_people'):
     columns=[r[1] for r in self.db.execute('PRAGMA table_info('+table+')')]
     for key in changed & old.keys():
      self.db.execute('INSERT INTO '+table+' VALUES ('+','.join('?' for _ in columns)+')',
                      tuple(old[key][k] for k in columns))
   result=self._person_event('unified_person_edit_undone','Operator undid '+event_id,current)
   self.db.execute('UPDATE unified_person_events SET undone_by=? WHERE id=?',(result['event_id'],event_id))
   return result
