// Locale controls the label format. The browser supplies the laptop's zone.
const localStamp = new Intl.DateTimeFormat('en-NZ', {
  day:'numeric', month:'short', year:'numeric', hourCycle:'h23',
  hour:'2-digit', minute:'2-digit', second:'2-digit', timeZoneName:'short',
});
const months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
function displayStamp(value) {
  if (typeof value !== 'string') return '';
  const match = /^(\d{4})[-:](\d\d)[-:](\d\d)(?:[T ]([01]\d|2[0-3]):([0-5]\d):([0-5]\d)(?:\.\d+)?(?:\s*(Z|[+-](?:0\d|1[0-4]):?[0-5]\d))?)?$/i.exec(value.trim());
  if (!match) return '';
  const [,year,month,day,hour,minute,second,offset] = match;
  if (+year < 1 || +month < 1 || +month > 12 || +day < 1 ||
      +day > new Date(Date.UTC(+year, +month, 0)).getUTCDate()) return '';
  const date = +day + ' ' + months[+month-1] + ' ' + year;
  if (!hour) return date;
  // Ingest folders, filenames and recorder clocks without an offset are already local.
  const time = hour + ':' + minute + ':' + second;
  if (!offset) return date + ', ' + time;
  const zone = offset.toUpperCase().replace(/^([+-]\d{2})(\d{2})$/, '$1:$2');
  return localStamp.format(new Date(year + '-' + month + '-' + day + 'T' + time + zone));
}

function clock(tags = {}) {
  const quicktime = displayStamp(tags?.['com.apple.quicktime.creationdate']);
  if (quicktime) return {label:'Recorded', value:quicktime, source:'Camera creation date'};
  const {date,creation_time:time} = tags || {};
  // Broadcast WAV stores recorder-local origination date and time separately.
  const wave = date && time && displayStamp(date + 'T' + time);
  if (wave) return {label:'Recorded', value:wave, source:'Recorder date and time'};
  const created = displayStamp(time);
  if (created) return {label:'File created', value:created, source:'Media creation metadata'};
  const day = displayStamp(date);
  if (day) return {label:'Media date', value:day, source:'Embedded date'};
}

export function recordingTime(asset) {
  const probe = asset.metadata?.probe;
  const embedded = clock(probe?.format?.tags);
  if (embedded) return embedded;
  for (const stream of probe?.streams || []) {
    if (stream?.codec_type !== asset.kind || stream.disposition?.attached_pic) continue;
    const timestamp = clock(stream.tags);
    if (timestamp) return timestamp;
  }
  const name = asset.name || '';
  const match = /^(?:DJI_|TX\d+_MIC\d+_)(\d{4})(\d\d)(\d\d)_?(\d\d)(\d\d)(\d\d)(?=[_.])/i.exec(name);
  if (match) {
    const [,y,m,d,h,min,s] = match;
    const estimate = displayStamp(y+'-'+m+'-'+d+'T'+h+':'+min+':'+s);
    if (estimate) return {label:'From filename',value:estimate,source:'Estimated recording time from filename'};
  }
  const day = displayStamp(asset.timecode_audio?.day);
  if (day) return {label:'Estimated recording day',value:day,source:'Audio sync date'};
  return null;
}

export function ingestLocation(asset) {
  const [folder,card,...rest] = (asset.original_relative_path || asset.relative_path || '').split('/');
  const day = displayStamp(folder.replace(/^(\d{4})(\d\d)(\d\d)$/, '$1-$2-$3'));
  return day && card ? day + (rest.length ? ' · '+card : '') : '';
}
