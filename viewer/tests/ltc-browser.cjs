// After npm run build: node tests/ltc-browser.cjs dist (Playwright, Chrome, ffmpeg).
// Synthetic camera audio substitutes two easily measured tones for mic and LTC.
// Only browser routing is under test. The backend decoder has its own fixtures.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const path=require('node:path');
const root=path.resolve(process.argv[2]||'dist');
const sample=(format,audio)=>execFileSync('ffmpeg',[
  '-hide_banner','-v','error','-f','lavfi','-i','color=s=160x90:r=24:d=8',
  '-f','lavfi','-i','aevalsrc='+audio+':s=48000:d=8',
  '-c:v','libx264','-preset','ultrafast','-g','24','-pix_fmt','yuv420p',
  '-c:a','aac','-b:a','192k',...(format==='mp4'?['-movflags','frag_keyframe+empty_moov']:[]),
  '-f',format,'pipe:1'
]);
const mic='0.35*sin(2*PI*750*t)';
const camera=sample('mp4',mic+'|0.35*sin(2*PI*3000*t)');
const segment=sample('mpegts',mic);
const silent=execFileSync('ffmpeg',[
  '-hide_banner','-v','error','-i','pipe:0','-an','-c:v','copy',
  '-movflags','frag_keyframe+empty_moov','-f','mp4','pipe:1'
],{input:camera});
function clip(name,listen){
  const row={stream:1,channels:2,ltc_channels:[1-listen],listen_channels:[listen]};
  return {id:name,name,relative_path:name,media_url:'/media/'+name,kind:'video',duration:8,
    timecode_audio:{...row,kind:'ltc',clock:200,rate:25,audio_streams:[row]}};
}
const clips=[clip('A.MP4',0),clip('B.MP4',1),clip('C.MP4',0),clip('D.MP4',0)];
clips[2].timecode_audio.audio_streams.push({stream:2,channels:1,ltc_channels:[],listen_channels:[0]});

// Tap each speaker just before the destination. Keep the original graph intact.
function monitor(disabled){
  if(disabled){
    window.AudioContext=window.webkitAudioContext=undefined;
    return;
  }
  const connect=AudioNode.prototype.connect;
  AudioNode.prototype.connect=function(destination,...args){
    const result=connect.call(this,destination,...args);
    if(destination===this.context.destination){
      const splitter=this.context.createChannelSplitter(2);
      connect.call(this,splitter);
      const taps=[0,1].map(side=>{
        const analyser=this.context.createAnalyser();
        analyser.fftSize=4096;
        analyser.smoothingTimeConstant=0;
        connect.call(splitter,analyser,side);
        return analyser;
      });
      window.contexts??=[];
      window.ctx=this.context;
      window.contexts.push(window.ctx);
      window.output=()=>taps.map(tap=>{
        const bins=new Float32Array(tap.frequencyBinCount);
        tap.getFloatFrequencyData(bins);
        return [750,3000].map(freq=>{
          const bin=Math.round(freq*tap.fftSize/tap.context.sampleRate);
          return Math.max(-140,...bins.slice(bin-2,bin+3));
        });
      });
    }
    return result;
  };
}
async function run(browser,disabled){
  const page=await browser.newPage();
  const errors=[],media=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(7000);
  await page.addInitScript(monitor,disabled);
  await page.route('**/*',route=>{
    const url=new URL(route.request().url());
    const pathname=url.pathname;
    if(pathname==='/api/catalog')return route.fulfill({json:{project:{id:'test'},assets:clips}});
    if(pathname==='/api/shoot')return route.fulfill({status:404});
    if(pathname.startsWith('/api/'))return route.fulfill({json:{}});
    if(pathname.startsWith('/media/')){
      media.push(pathname+url.search);
      if(url.search==='?listen=playlist')return route.fulfill({
        contentType:'application/vnd.apple.mpegurl',
        body:'#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:8\n#EXT-X-PLAYLIST-TYPE:VOD\n#EXTINF:8,\n'+pathname+'?listen=0.ts\n#EXT-X-ENDLIST\n'
      });
      if(url.search==='?listen=0.ts')return route.fulfill({body:segment,contentType:'video/mp2t'});
      const start=Number(route.request().headers().range?.match(/bytes=(\d+)-/)?.[1]||0);
      const file=pathname.endsWith('D.MP4')?silent:camera;
      return route.fulfill({body:file.subarray(start),status:206,contentType:'video/mp4',
        headers:{'accept-ranges':'bytes','content-range':'bytes '+start+'-'+(file.length-1)+'/'+file.length}});
    }
    if(pathname==='/')return route.fulfill({path:path.join(root,'index.html')});
    if(pathname.startsWith('/assets/'))return route.fulfill({path:path.join(root,pathname)});
    return route.abort();
  });
  const video=page.locator('.detail-panel video');
  const select=async index=>{
    await page.locator('.asset-card').filter({hasText:clips[index].name}).click();
    await page.locator('.detail-panel').getByRole('heading',{name:clips[index].name}).waitFor();
    assert.equal(await video.count(),1);
  };
  const play=async()=>{
    await video.evaluate(v=>v.play());
    await page.waitForFunction(()=>document.querySelector('.detail-panel video').currentTime>.15);
  };
  const check=async (side,expected=-23)=>{
    await page.waitForFunction(([side,expected])=>window.output?.().every(pair=>
      Math.abs(pair[side]-expected)<1.8 && pair[1-side]<-58),[side,expected]);
    return (await page.evaluate(()=>window.output()))[0][side];
  };
  try{
    await page.goto('http://127.0.0.1:9999/',{waitUntil:'domcontentloaded'});
    await select(0);
    if(!disabled){
      await play();
      // Stay on the first clip through the delayed audio-decoder check.
      await page.waitForFunction(()=>document.querySelector('.detail-panel video').currentTime>1);
      const full=await check(0);
      await video.evaluate(v=>v.pause());
      await page.waitForFunction(()=>window.ctx.state==='suspended');
      await video.evaluate(v=>v.play());
      await page.waitForFunction(()=>window.ctx.state==='running');
      await video.evaluate(v=>{v.volume=.25;});
      const quiet=await check(0,full-12);
      await video.evaluate(v=>{v.muted=true;});
      await page.waitForFunction(()=>window.output().flat().every(v=>v<-70));
      await video.evaluate(v=>{v.currentTime=4;v.muted=false;v.volume=1;});
      await page.waitForFunction(()=>document.querySelector('.detail-panel video').currentTime>4.15);
      await check(0,full);
      for(let i=0;i<6;i++){
        const side=(i+1)%2;
        await select(side);
        await play();
        await check(side);
      }
      assert(!media.some(u=>u.includes('?listen=')),media.join(', '));
      console.log('Both speakers passed, suppressed channel below -58 dB, volume change', (quiet-full).toFixed(1),'dB, mute, seek and six switches passed.');
      await select(2);
      await page.waitForFunction(()=>window.contexts.every(ctx=>ctx.state==='closed'));
    }
    await play();
    const fallback=disabled?'A.MP4':'C.MP4';
    assert(media.includes('/media/'+fallback+'?listen=0.ts'),media.join(', '));
    assert(!media.includes('/media/'+fallback),'Unsafe original playback');
    assert.equal(await video.evaluate(v=>v.muted),false,'cleaned fallback unexpectedly muted');
    assert.deepEqual(errors,[]);
    if(!disabled){
      await select(3);
      await video.evaluate(v=>{v.volume=.6;v.currentTime=2;return v.play();});
      await page.waitForFunction(()=>{
        const v=document.querySelector('.detail-panel video');
        return v.dataset.preview==='clean' && v.currentTime>2.5 && !v.paused;
      });
      assert(media.includes('/media/D.MP4?listen=0.ts'));
      assert.equal(await video.evaluate(v=>v.volume),.6);
      assert.equal(await video.evaluate(v=>v.muted),false);
      assert.deepEqual(errors,[]);
      console.log('Missing audio triggers fallback and preserves playback, volume and position.');
    }
    console.log(disabled?'Web Audio unavailable':'Multiple audio streams','used cleaned HLS.');
  }catch(error){
    console.error({errors,media,player:await video.evaluate(v=>({url:v.currentSrc,muted:v.muted,paused:v.paused,position:v.currentTime,output:JSON.stringify(window.output?.())})).catch(()=>null)});
    throw error;
  }finally{await page.close();}
}
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
  try{
    await run(browser,true);
    await run(browser,false);
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
