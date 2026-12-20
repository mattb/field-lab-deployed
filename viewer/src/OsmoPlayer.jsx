import React, {useEffect,useRef,useState} from 'react';
import {stamp} from './data.js';
import './osmo.css';
import {smoother} from './osmo-motion.js';

// Sample the two circular images directly. This is a viewing approximation,
// without the camera-specific calibration or stabilization of a final stitch.
function renderer(canvas,video,view) {
  const gl=canvas.getContext('webgl',{alpha:false,antialias:false});
  if(!gl) throw Error('WebGL unavailable');
  const program=gl.createProgram();
  function shader(type,code){
    const s=gl.createShader(type);
    gl.shaderSource(s,code);
    gl.compileShader(s);
    gl.attachShader(program,s);
    gl.deleteShader(s);
  }
  shader(gl.VERTEX_SHADER,'attribute vec2 p; varying vec2 uv; void main(){uv=p; gl_Position=vec4(p,0.,1.);}');
  shader(gl.FRAGMENT_SHADER,`
    precision highp float;
    varying vec2 uv;
    uniform vec4 camera;
    uniform sampler2D lenses;
    uniform vec2 correction;
    vec4 lens(vec3 d,float side){
      float r=acos(clamp(side*d.z,-1.,1.))/radians(97.);
      vec2 xy=vec2(side*d.x,-d.y)/max(length(d.xy),0.00001);
      return texture2D(lenses,vec2(0.5-side*0.25,0.5)+min(r,.999)*xy*vec2(0.25,0.5));
    }
    void main(){
      vec3 d=normalize(vec3(uv.x*camera.z,uv.y,camera.w));
      float a=camera.x,b=camera.y;
      d.yz=mat2(cos(b),-sin(b),sin(b),cos(b))*d.yz;
      d.xz=mat2(cos(a),-sin(a),sin(a),cos(a))*d.xz;
      float u=correction.x,v=correction.y;
      d.xz=mat2(cos(u),-sin(u),sin(u),cos(u))*d.xz;
      d.yz=mat2(cos(v),-sin(v),sin(v),cos(v))*d.yz;
      // Feather two degrees on either side of the seam.
      gl_FragColor=mix(lens(d,-1.),lens(d,1.),smoothstep(-.035,.035,d.z));
    }`);
  gl.linkProgram(program);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error('Could not draw panorama');
  gl.useProgram(program);
  const buffer=gl.createBuffer(),tex=gl.createTexture();
  gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
  const p=gl.getAttribLocation(program,'p'),camera=gl.getUniformLocation(program,'camera');
  gl.enableVertexAttribArray(p);
  gl.vertexAttribPointer(p,2,gl.FLOAT,false,0,0);
  gl.bindTexture(gl.TEXTURE_2D,tex);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
  for(const key of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D,key,gl.CLAMP_TO_EDGE);
  const offset=gl.getUniformLocation(program,'correction');
  let estimate,delta=[0,0];
  function draw(){
    if(video.readyState<2)return;
    const {yaw,pitch,zoom}=view.current;
    gl.uniform4f(camera,yaw,pitch,canvas.width/canvas.height,zoom);
    gl.uniform2fv(offset,delta);
    gl.drawArrays(gl.TRIANGLES,0,3);
  }
  function frame(){
    if(video.readyState<2)return;
    if(view.current.smooth){
      try {estimate??=smoother();delta=estimate(video);}
      catch {estimate=null;delta=[0,0];}
    }else {estimate=null;delta=[0,0];}
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,video);
    draw();
  }
  const resize=new ResizeObserver(()=>{
    canvas.width=Math.min(1920,Math.max(1,canvas.clientWidth*devicePixelRatio));
    canvas.height=Math.max(1,canvas.width*canvas.clientHeight/Math.max(1,canvas.clientWidth));
    gl.viewport(0,0,canvas.width,canvas.height);
    draw();
  });
  resize.observe(canvas);
  let token;
  function next(){frame();token=video.requestVideoFrameCallback(next);}
  for(const event of ['loadeddata','seeked','pause'])video.addEventListener(event,frame);
  if(video.requestVideoFrameCallback) next();
  else video.addEventListener('timeupdate',frame);
  return {draw,frame,dispose(){
    resize.disconnect();
    if(token!==undefined)video.cancelVideoFrameCallback(token);
    for(const event of ['loadeddata','seeked','pause','timeupdate'])video.removeEventListener(event,frame);
    gl.deleteTexture(tex);gl.deleteBuffer(buffer);gl.deleteProgram(program);
  }};
}

const initial=()=>({yaw:0,pitch:0,zoom:1.45});
export function OsmoPlayer({src,mediaRef,onReady,onTime,playhead}){
  const fallbackPreview=useRef(),canvas=useRef(),view=useRef(initial()),render=useRef(),drag=useRef();
  const [playing,play]=useState(false),[muted,mute]=useState(false),[duration,setDuration]=useState(0);
  const [smooth,setSmooth]=useState(false);
  const [status,setStatus]=useState('Loading 360° preview…'),[flat,setFlat]=useState(false);
  useEffect(()=>{
    const video=mediaRef.current;
    let closed=false,hls,original=false;
    try {render.current=renderer(canvas.current,video,view);}
    catch {setFlat(true);}
    const lost=()=>setFlat(true);
    canvas.current.addEventListener('webglcontextlost',lost);
    const surface=canvas.current;
    const fail=()=>{if(!closed)setStatus('Preview unavailable. Open the original in DJI Studio.');};
    async function fallback(){
      if(closed)return;
      if(original){fail();return;}
      original=true;
      setStatus('Preparing 360° preview from the original…');
      const url=src+'?osmo=playlist';
      if(video.canPlayType('application/vnd.apple.mpegurl')){video.src=url;return;}
      try {
        const {default:Hls}=await import('hls.js');
        if(closed)return;
        if(!Hls.isSupported()){fail();return;}
        hls=new Hls({maxBufferLength:8,maxMaxBufferLength:12,backBufferLength:8,enableWorker:false});
        hls.on(Hls.Events.ERROR,(_,d)=>{if(d.fatal)fail();});
        video.removeAttribute('src');video.load();
        hls.loadSource(url);hls.attachMedia(video);
      } catch {fail();}
    }
    fallbackPreview.current=fallback;
    video.addEventListener('error',fallback);
    // Only use the fast path for a companion with two side-by-side lenses.
    if(src)video.src=src+'?osmo=proxy';else fail();
    return ()=>{
      closed=true;fallbackPreview.current=null;
      video.removeEventListener('error',fallback);
      surface.removeEventListener('webglcontextlost',lost);
      render.current?.dispose();hls?.destroy();
      video.pause();video.removeAttribute('src');video.load();
    };
  },[src,mediaRef]);
  function move(x,y){
    const v=view.current;
    v.yaw+=x;v.pitch=Math.max(-1.57,Math.min(1.57,v.pitch+y));
    render.current?.draw();
  }
  function zoom(factor){
    view.current.zoom=Math.max(.8,Math.min(4,view.current.zoom*factor));
    render.current?.draw();
  }
  function toggle(){
    const v=mediaRef.current;
    if(v.paused)v.play().catch(error=>{
      if(error.name!=='AbortError')setStatus('Playback paused. Try Play again or open the original in DJI Studio.');
    });else v.pause();
  }
  return <section className="osmo">
    <div className="osmo-view">
      <video ref={mediaRef} disablePictureInPicture playsInline preload="auto" muted={muted}
        style={{display:flat?'block':'none'}} onLoadedMetadata={e=>{
          if(Math.abs(e.target.videoWidth/e.target.videoHeight-2)>.02){fallbackPreview.current?.();return;}
          onReady();
        }}
        onDurationChange={e=>setDuration(Number.isFinite(e.target.duration)?e.target.duration:0)}
        onTimeUpdate={e=>onTime(e.target.currentTime)} onLoadedData={()=>setStatus('')}
        onWaiting={()=>setStatus('Loading 360° preview…')} onCanPlay={()=>setStatus('')}
        onPlaying={()=>setStatus('')} onPlay={()=>play(true)} onPause={()=>play(false)}/>
      <canvas hidden={flat} tabIndex={0} ref={canvas} aria-label="360° preview. Drag or use arrow keys to look around."
        onKeyDown={e=>{
          const delta={ArrowRight:[.15,0],ArrowLeft:[-.15,0],ArrowUp:[0,.15],ArrowDown:[0,-.15]}[e.key];
          if(delta){e.preventDefault();move(...delta);}
          if(e.key===' '){e.preventDefault();toggle();}
        }}
        onPointerDown={e=>{e.currentTarget.setPointerCapture(e.pointerId);drag.current=[e.clientX,e.clientY];}}
        onLostPointerCapture={()=>drag.current=null}
        onPointerMove={e=>{
          if(!drag.current)return;
          const k=2/(view.current.zoom*e.currentTarget.clientHeight);
          move((drag.current[0]-e.clientX)*k,(e.clientY-drag.current[1])*k);
          drag.current=[e.clientX,e.clientY];
        }}/>
      {status&&<span role="status">{status}</span>}
    </div>
    <div className="osmo-bar">
      <button onClick={toggle} disabled={!duration}>{playing?'Pause':'Play'}</button>
      <span>{stamp(playhead)}</span>
      <input type="range" aria-label="Seek" min="0" max={duration} step="0.01" value={playhead}
        onChange={e=>{mediaRef.current.currentTime=Number(e.target.value);onTime(Number(e.target.value));}}/>
      <span>{stamp(duration)}</span>
      <button onClick={()=>mute(!muted)}>{muted?'Unmute':'Mute'}</button>
      <button onClick={e=>document.fullscreenElement?document.exitFullscreen():e.currentTarget.closest('.osmo').requestFullscreen()}>Full screen</button>
    </div>
    <div className="osmo-bar">{flat?'Dual lens preview · Enable WebGL to look around':<>
      <span>360° preview · Drag to look around</span>
      <label><input type="checkbox" checked={smooth} onChange={e=>{
        view.current.smooth=e.target.checked;setSmooth(e.target.checked);render.current?.frame();
      }}/> Smooth motion</label>
      <button onClick={()=>zoom(.8)} aria-label="Zoom out">−</button>
      <button onClick={()=>zoom(1.25)} aria-label="Zoom in">+</button>
      <button onClick={()=>{view.current={...initial(),smooth};render.current?.draw();}}>Reset view</button>
    </>}</div>
  </section>;
}
