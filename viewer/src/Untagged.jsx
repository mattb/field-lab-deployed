import React from 'react';
import {isUntagged} from './browse.js';
import './untagged.css';

export function UntaggedBadge({asset,data}){
 return isUntagged(asset,data)?<span className="untagged-badge">Untagged</span>:null;
}
export function UntaggedFilter({checked,onChange}){
 return <label className="untagged-filter"><input type="checkbox" checked={checked} onChange={e=>onChange(e.target.checked)}/> Untagged only</label>;
}
