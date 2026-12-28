"""Transactions shared by early annotation, copy and retry after dropped responses."""
from __future__ import annotations

import hashlib
import json
import time


class OperatorEdits:
    def resolve_content(self, content_id):
        row = self.db.execute('SELECT sha FROM clip_bindings WHERE asset_id=?', (content_id,)).fetchone()
        return row[0] if row else content_id

    def bind_content(self, asset_id, sha):
        """Bind early edits to verified content exactly once, even across process restarts."""
        if not asset_id or not sha or asset_id == sha:
            raise ValueError('Invalid clip binding')
        with self._transaction():
            previous = self.resolve_content(asset_id)
            if previous == sha:
                return
            if previous != asset_id:
                raise ValueError('The clip changed during indexing. Refresh before continuing.')
            self.db.execute('INSERT INTO clip_bindings VALUES(?,?)', (asset_id, sha))
            notes = self.db.execute('UPDATE annotations SET content_id=? WHERE content_id=?', (sha, asset_id))
            self.db.execute('INSERT OR IGNORE INTO manual_clip_people SELECT ?,origin FROM manual_clip_people WHERE content_id=?', (sha, asset_id))
            people = self.db.execute('DELETE FROM manual_clip_people WHERE content_id=?', (asset_id,))
            # A provisional clip has no embeddings or inheritance suggestions.
            provisional = self.db.execute('SELECT revision FROM asset_tag_state WHERE content_id=?', (asset_id,)).fetchone()
            if provisional:
                offset = self.db.execute('SELECT COALESCE(MAX(position)+1,0) FROM asset_tags WHERE content_id=?', (sha,)).fetchone()[0]
                self._bind_tag_restore(asset_id,sha,offset)
                self.db.execute('''INSERT OR IGNORE INTO asset_tags
                    SELECT ?,tag_id,position+? FROM asset_tags WHERE content_id=?''', (sha, offset, asset_id))
                self.db.execute('DELETE FROM asset_tags WHERE content_id=?', (asset_id,))
                self.db.execute('DELETE FROM asset_tag_state WHERE content_id=?', (asset_id,))
            if provisional:
                # Invalidate both pre-bind revisions to avoid overwriting a duplicate's existing tags.
                self.db.execute('''INSERT INTO asset_tag_state VALUES(?,?) ON CONFLICT(content_id)
                    DO UPDATE SET revision=max(revision+1,excluded.revision+1)''',
                    (sha, (provisional[0] if provisional else 0) + 1))
            if notes.rowcount or people.rowcount or provisional:
                self._audit('early_edits_bound', {'asset_id':asset_id, 'content_id':sha})

    def apply_once(self, path, request, action):
        """Remember a committed result before acknowledging it to the browser."""
        from .project_store import _json, _text
        token = _text(request['request_id'],128)
        digest = hashlib.sha256(_json([path, request]).encode()).hexdigest()
        with self._transaction():
            row = self.db.execute('SELECT digest,result FROM edit_receipts WHERE token=?', (token,)).fetchone()
            if row:
                if digest != row['digest']:
                    raise ValueError('This request already saved a different edit. Review the clip.')
                return json.loads(row['result'])
            result = action()
            self.db.execute('INSERT INTO edit_receipts VALUES(?,?,?,?)', (token,digest,_json(result),time.time()))
            return result

    def copy_metadata(self, source, targets, *, include_timed=False, durations=None):
        from .project_store import _id, _json
        if not isinstance(targets,list) or not 1 <= len(targets) <= 500:
            raise ValueError('Choose between 1 and 500 clips')
        with self._transaction():
            source = self.resolve_content(source)
            tags = self.asset_tags(source, vocabulary=False)['tags']
            notes = [n for n in self.annotations(source) if n['source']=='operator' and
                     (n['start'] is None or include_timed)]
            if not tags and not notes:
                raise ValueError('This clip has no saved tags or matching operator notes.')
            changes = []
            seen = {source}
            for original in targets:
                dest = self.resolve_content(original)
                if dest in seen:
                    continue
                seen.add(dest)
                before = self.asset_tags(dest, vocabulary=False)
                added = [t for t in tags if t not in before['tags']]
                if added:
                    self.set_asset_tags(dest,[t['name'] for t in before['tags'] + added],before['revision'],vocabulary=False)
                existing = {self._note_key(n) for n in self.annotations(dest) if n['source']=='operator'}
                created = {}
                for n in notes:
                    key = self._note_key(n)
                    if key in existing:
                        continue
                    if n['end'] is not None and (not (durations or {}).get(original) or n['end'] > durations[original]):
                        raise ValueError('A selected clip is too short or still loading. Exclude timed notes.')
                    nid = self.add_annotation(dest,n['text'],metadata=n['metadata'],start=n['start'],end=n['end'])
                    created[nid] = key
                    existing.add(key)
                if added or created:
                    changes.append({'content':dest,'tags':[t['id'] for t in added],
                                    'revision':before['revision'] + int(bool(added)), 'notes':created})
            if not changes:
                return {'changed':0}
            event = _id('copy')
            self.db.execute('INSERT INTO metadata_copies VALUES(?,?,?,?,NULL)',(event,source,_json(changes),time.time()))
            self._audit('metadata_copied', {'source':source,'event_id':event,'count':len(changes)})
            return {'changed':len(changes),'event_id':event}

    @staticmethod
    def _note_key(note):
        from .project_store import _json
        return hashlib.sha256(_json([note[k] for k in ('text','start','end','metadata')]).encode()).hexdigest()

    def undo_metadata_copy(self, event_id):
        with self._transaction():
            row = self.db.execute('SELECT changes,undone FROM metadata_copies WHERE id=?',(event_id,)).fetchone()
            if not row:
                raise ValueError('Unknown copy')
            if row['undone']:
                return {'changed':0}
            changes = json.loads(row['changes'])
            for item in changes:
                dest = self.resolve_content(item['content'])
                if item['tags']:
                    current = self.asset_tags(dest, vocabulary=False)
                    if current['revision'] != item['revision'] and dest == item['content']:
                        raise ValueError('Tags changed after this copy. Review the selected clips before undoing.')
                    if dest != item['content']:
                        # Only undo tags if this was an unambiguous one-to-one move.
                        bindings = self.db.execute('SELECT count(*) FROM clip_bindings WHERE sha=?',(dest,)).fetchone()[0]
                        if bindings != 1 or current['revision'] != item['revision'] + 1:
                            raise ValueError('Clip identity or tags changed after copying. Review before undoing.')
                    self.set_asset_tags(dest,[t['name'] for t in current['tags'] if t['id'] not in item['tags']],
                                        current['revision'],vocabulary=False)
                for nid, key in item['notes'].items():
                    note = self.db.execute('SELECT * FROM annotations WHERE id=? AND content_id=?',(nid,dest)).fetchone()
                    if not note or self._note_key(dict(note,metadata=json.loads(note['metadata']))) != key:
                        raise ValueError('A copied note has been edited. Review it before undoing.')
                    if self.db.execute("SELECT 1 FROM links WHERE annotation_id=? AND status='accepted'", (nid,)).fetchone():
                        raise ValueError('A copied note has been inherited by another clip. Review it before undoing.')
                    self.db.execute("DELETE FROM links WHERE annotation_id=? AND status='suggested'",(nid,))
                    self.db.execute('DELETE FROM annotations WHERE id=?',(nid,))
            self.db.execute('UPDATE metadata_copies SET undone=? WHERE id=?',(time.time(),event_id))
            self._audit('metadata_copy_undone',{'event_id':event_id})
            return {'changed':len(changes)}
