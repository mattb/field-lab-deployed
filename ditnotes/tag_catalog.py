"""Project-wide tag edits. Keep one inverse operation, independent of clip-copy Undo."""
import json
import time

# Keep the old vocabulary and assignments intact when opening a pre-group project.
SCHEMA = """
CREATE TABLE IF NOT EXISTS tag_groups(
  id TEXT PRIMARY KEY,canonical_key TEXT NOT NULL UNIQUE,name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tag_membership(
  tag_id TEXT PRIMARY KEY REFERENCES tag_vocabulary(id) ON DELETE CASCADE,
  group_id TEXT NOT NULL REFERENCES tag_groups(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS tag_suppression(canonical_key TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS retired_tags(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS tag_restore(
  content_id TEXT PRIMARY KEY, position INTEGER NOT NULL, remove_target TEXT);
CREATE TABLE IF NOT EXISTS tag_management(
  singleton INTEGER PRIMARY KEY CHECK(singleton=1), revision INTEGER NOT NULL,
  event_id TEXT, inverse TEXT);
"""

TAG_DATA = """SELECT t.id,t.name,t.canonical_key,g.id AS group_id,g.name AS group_name
              FROM tag_vocabulary t LEFT JOIN tag_membership m ON m.tag_id=t.id
              LEFT JOIN tag_groups g ON g.id=m.group_id"""


def tag_data(row):
    tag = {'id': row['id'], 'name': row['name']}
    if row['group_id']:
        tag.update(group_id=row['group_id'], group_name=row['group_name'])
    return tag


class TagCatalog:
    @property
    def tag_revision(self):
        row = self.db.execute('SELECT revision FROM tag_management').fetchone()
        return row[0] if row else 0

    def tag_groups(self):
        return [dict(r) for r in self.db.execute('SELECT id,name FROM tag_groups ORDER BY canonical_key')]

    def removed_tag_ids(self):
        return [r[0] for r in self.db.execute(
            'SELECT id FROM retired_tags EXCEPT SELECT id FROM tag_vocabulary ORDER BY id')]

    def manage_tags(self, request):
        from .project_store import _id, _json, TagConflict
        with self._transaction():
            revision = self.tag_revision
            if type(request.get('base_revision')) is not int or request['base_revision'] != revision:
                raise TagConflict({'entity':'tags', 'tag_revision':revision})
            action = request.get('action')
            if action == 'undo':
                row = self.db.execute('SELECT inverse FROM tag_management WHERE event_id=?',
                                      (request.get('event_id'),)).fetchone()
                if not row or not row[0]:
                    raise ValueError('This edit has already changed. Check the latest tags.')
                self._undo_tag_edit(json.loads(row[0]))
                self.db.execute('DELETE FROM tag_restore')
                event, inverse = None, None
            else:
                self.db.execute('DELETE FROM tag_restore')
                event = _id('tag_edit')
                inverse = _json(self._edit_tag(request))
            self.db.execute('INSERT OR REPLACE INTO tag_management VALUES(1,?,?,?)',
                            (revision + 1, event, inverse))
            self._audit('tags_managed', {'action':action, 'event_id':event or request.get('event_id'),
                                         'tag_id':request.get('tag_id'), 'group_id':request.get('group_id')})
            return {'saved':True,'event_id':event,'revision':self.edit_revision,'tag_revision':revision+1}

    def _set_group(self, tag, group):
        self.db.execute('DELETE FROM tag_membership WHERE tag_id=?', (tag,))
        if group is not None:
            self.db.execute('INSERT INTO tag_membership VALUES (?,?)', (tag, group))

    def _save_group(self, group, value):
        from .project_store import normalized_tag
        key, name = normalized_tag(value)
        if self.db.execute('SELECT 1 FROM tag_groups WHERE canonical_key=? AND id<>?',(key,group)).fetchone():
            raise ValueError('That group already exists. Choose another name.')
        self.db.execute('''INSERT INTO tag_groups VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET
                        canonical_key=excluded.canonical_key,name=excluded.name''',(group,key,name))

    def _organize_tags(self, request):
        from .project_store import _id
        ids = request.get('tag_ids')
        if not isinstance(ids,list) or not ids or not all(isinstance(tag,str) for tag in ids):
            raise ValueError('Select one or more tags.')
        if ('name' in request) == ('group_id' in request):
            raise ValueError('Choose a group or enter a new group name.')
        vocabulary = {t['id']:t for t in self.tag_vocabulary()}
        if any(tag not in vocabulary for tag in ids):
            raise ValueError('Choose tags from the current list.')

        prior = {'action':'organize', 'memberships':{tag:vocabulary[tag].get('group_id') for tag in ids}}
        group = request.get('group_id')
        if 'name' in request:
            group = prior['created'] = _id('tag_group')
            self._save_group(group,request['name'])
        elif group is not None:
            if not isinstance(group,str) or not self.db.execute(
                    'SELECT 1 FROM tag_groups WHERE id=?',(group,)).fetchone():
                raise ValueError('Choose an existing group.')
        for tag, previous in prior['memberships'].items():
            if group != previous:
                self._materialize_tag(vocabulary[tag])
                self._set_group(tag,group)
        return prior

    def _edit_tag(self, request):
        from .project_store import _id, normalized_tag
        action = request.get('action')
        group = request.get('group_id')
        if action == 'organize':
            return self._organize_tags(request)
        prior = {'action':action}
        if action in ('rename_group','delete_group') or (action == 'move' and group is not None):
            row = self.db.execute('SELECT * FROM tag_groups WHERE id=?',(group,)).fetchone()
            if not row:
                raise ValueError('Choose an existing group.')
            prior['group'] = dict(row)
        if action in ('create_group','rename_group'):
            if action == 'create_group':
                group = prior['created'] = _id('tag_group')
            self._save_group(group,request.get('name'))
        elif action == 'delete_group':
            prior['members'] = [r[0] for r in self.db.execute(
                'SELECT tag_id FROM tag_membership WHERE group_id=?',(group,))]
            self.db.execute('DELETE FROM tag_groups WHERE id=?',(group,))
        elif action in ('rename','delete','merge','move'):
            vocabulary = {t['id']:t for t in self.tag_vocabulary()}
            tag = vocabulary.get(request.get('tag_id'))
            if not tag:
                raise ValueError('Choose a tag from the current list.')
            source = tag['id']
            key = normalized_tag(tag['name'])[0]
            prior['tag'] = tag
            # Note-only suggestions can be managed without editing the underlying note.
            self._materialize_tag(tag)
            if action == 'move':
                self._set_group(source,group)
                return prior
            if action == 'rename':
                new_key, name = normalized_tag(request.get('name'))
                if any(t['id'] != source and normalized_tag(t['name'])[0] == new_key
                       for t in vocabulary.values()):
                    raise ValueError('That tag already exists. Choose Merge into to combine them.')
                self.db.execute('UPDATE tag_vocabulary SET canonical_key=?, name=? WHERE id=?',
                                (new_key,name,source))
                self._touch_tagged_clips(source)
                if new_key == key:
                    return prior
            else:
                target = None
                if action == 'merge':
                    dest = vocabulary.get(request.get('target_id'))
                    if not dest or dest['id'] == source:
                        raise ValueError('Choose a different tag to merge into.')
                    self._materialize_tag(dest)
                    target = dest['id']
                prior['created_at'] = self.db.execute(
                    'SELECT created_at FROM tag_vocabulary WHERE id=?',(source,)).fetchone()[0]
                self.db.execute('''
                    INSERT INTO tag_restore(content_id,position,remove_target)
                    SELECT a.content_id,a.position,CASE WHEN b.tag_id IS NULL THEN ? END
                    FROM asset_tags a LEFT JOIN asset_tags b ON
                      a.content_id=b.content_id AND b.tag_id=? WHERE a.tag_id=?''',(target,target,source))
                self._touch_tagged_clips(source)
                if target:
                    self.db.execute('UPDATE OR IGNORE asset_tags SET tag_id=? WHERE tag_id=?',(target,source))
                self.db.execute('DELETE FROM asset_tags WHERE tag_id=?',(source,))
                self.db.execute('DELETE FROM tag_vocabulary WHERE id=?',(source,))
                self.db.execute('INSERT OR IGNORE INTO retired_tags VALUES(?)',(source,))
            prior['suppressed'] = self.db.execute(
                'INSERT OR IGNORE INTO tag_suppression VALUES(?)',(key,)).rowcount
        else:
            raise ValueError('Choose a tag action.')
        return prior

    def _materialize_tag(self, tag, created_at=None):
        from .project_store import normalized_tag
        key, name = normalized_tag(tag['name'])
        self.db.execute('INSERT INTO tag_vocabulary VALUES(?,?,?,?) ON CONFLICT(id) DO NOTHING',
                        (tag['id'],key,name,time.time() if created_at is None else created_at))

    def _touch_tagged_clips(self, tag):
        self.db.execute('''UPDATE asset_tag_state SET revision=revision+1 WHERE content_id IN
                        (SELECT content_id FROM asset_tags WHERE tag_id=?)''',(tag,))

    def _bind_tag_restore(self, asset_id, sha, offset):
        """Undo follows early edits. Never remove a tag supplied by the other copy."""
        rows = {r['content_id']:r for r in self.db.execute(
            'SELECT * FROM tag_restore WHERE content_id IN (?,?)',(asset_id,sha))}
        if not rows:
            return
        # Keep the verified clip's ordering when both copies were affected.
        position = rows[sha]['position'] if sha in rows else offset + rows[asset_id]['position']
        target = next(iter(rows.values()))['remove_target']
        if target:
            for clip in (asset_id,sha):
                if clip in rows:
                    independent = not rows[clip]['remove_target']
                else:
                    independent = self.db.execute(
                        'SELECT 1 FROM asset_tags WHERE content_id=? AND tag_id=?',(clip,target)).fetchone()
                if independent:
                    target = None
                    break
        self.db.execute('DELETE FROM tag_restore WHERE content_id=?',(asset_id,))
        self.db.execute('INSERT OR REPLACE INTO tag_restore VALUES(?,?,?)',(sha,position,target))

    def _undo_tag_edit(self, prior):
        from .project_store import normalized_tag
        action = prior['action']
        if action in ('create_group','organize'):
            for tag, group in prior.get('memberships',{}).items():
                self._set_group(tag,group)
            if 'created' in prior:
                self.db.execute('DELETE FROM tag_groups WHERE id=?',(prior['created'],))
        elif action in ('rename_group','delete_group'):
            g = prior['group']
            self.db.execute('''INSERT INTO tag_groups VALUES(:id,:canonical_key,:name)
                            ON CONFLICT(id) DO UPDATE SET canonical_key=excluded.canonical_key,
                            name=excluded.name''',g)
            self.db.executemany('INSERT INTO tag_membership VALUES(?,?)',
                                ((tag,g['id']) for tag in prior.get('members',[])))
        else:
            tag = prior['tag']
            source = tag['id']
            key, name = normalized_tag(tag['name'])
            if action == 'move':
                self._set_group(source,tag.get('group_id'))
                return
            if prior.get('suppressed'):
                self.db.execute('DELETE FROM tag_suppression WHERE canonical_key=?',(key,))
            if self.db.execute('SELECT 1 FROM tag_vocabulary WHERE canonical_key=? AND id<>?',
                               (key,source)).fetchone():
                raise ValueError('The old name is in use again. Your newer tags are still saved.')
            if action == 'rename':
                self.db.execute('''INSERT OR IGNORE INTO tag_suppression
                    SELECT canonical_key FROM tag_vocabulary WHERE id=? AND canonical_key<>?''',(source,key))
                self.db.execute('UPDATE tag_vocabulary SET canonical_key=?,name=? WHERE id=?',
                                (key,name,source))
                self._touch_tagged_clips(source)
                return
            if self.db.execute('SELECT 1 FROM tag_vocabulary WHERE id=? AND canonical_key<>?',
                               (source,key)).fetchone():
                raise ValueError('This tag has since been reused. Your newer tags are still saved.')
            self._materialize_tag(tag,prior.get('created_at'))
            self._set_group(source,tag.get('group_id'))
            # Only reverse memberships introduced by this operation.
            for clip,position,target in self.db.execute('SELECT * FROM tag_restore'):
                if target:
                    self.db.execute('DELETE FROM asset_tags WHERE content_id=? AND tag_id=?',(clip,target))
                if not self.db.execute('SELECT 1 FROM asset_tags WHERE content_id=? AND tag_id=?',
                                       (clip,source)).fetchone():
                    if self.db.execute('SELECT 1 FROM asset_tags WHERE content_id=? AND position=?',
                                       (clip,position)).fetchone():
                        self.db.execute('UPDATE asset_tags SET position=position+1 WHERE content_id=? AND position>=?',
                                        (clip,position))
                    self.db.execute('INSERT INTO asset_tags VALUES(?,?,?)',(clip,source,position))
                self.db.execute('UPDATE asset_tag_state SET revision=revision+1 WHERE content_id=?',(clip,))
