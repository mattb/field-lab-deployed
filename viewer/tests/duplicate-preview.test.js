import test from 'node:test';
import assert from 'node:assert/strict';
import {duplicatePreview} from '../src/duplicate-preview.js';

test('comparison uses each physical file on the selected primary', () => {
  const base = '/primaries/annex';
  const assets = ['','/primaries/annex'].flatMap(metadata_base =>
    ['first','later'].map(id => ({metadata_base, original_asset_id:id, id:metadata_base+id,
      relative_path:id+'/001.mp4', media_url:metadata_base+'/media/'+id+'/001.mp4',content_id:'same'})));
  const copy = {asset:'later', path:'later/001.mp4'};
  assert.equal(duplicatePreview({assets},copy,base).src, base+'/media/later/001.mp4');
  assert.equal(duplicatePreview({assets},copy,'/primaries/missing'), null);
  assert.equal(duplicatePreview({assets},{...copy,asset:'first'},base), null);
});
test('comparison honors LRF and timecode playback rules', () => {
  function sample(path, props) {
    const asset={relative_path:path,id:'one',media_url:'/media/'+path,...props};
    return duplicatePreview({assets:[asset]}, {asset:'one',path}, '');
  }
  assert.equal(sample('clip.OSV',{}).kind,'osmo');
  assert.equal(sample('clip.MOV',{audio_check_pending:true}).muted,true);
  const timecode_audio={ltc_channels:[1],listen_channels:[0]};
  assert.equal(sample('clip.MOV',{timecode_audio}).clean,true);
  assert.equal(sample('clip.WAV',{kind:'audio',timecode_audio:{ltc_channels:[0]}}).kind,'tone');
});
