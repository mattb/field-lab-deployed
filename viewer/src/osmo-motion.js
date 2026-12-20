// Compare small patches near both optical axes. Background motion should
// agree horizontally and reverse vertically across opposing fisheye lenses.
const width=192, side=96, radius=3;
const median=values=>values.sort((a,b)=>a-b)[Math.floor(values.length/2)];
const clamp=(x,bound)=>Math.max(-bound,Math.min(bound,x));
function displacement(a,b,at){
  let best=Infinity,dx=0,dy=0,still=0;
  for(let y=-radius;y<=radius;y++)for(let x=-radius;x<=radius;x++){
    let diff=0;
    const offset=y*width+x;
    for(let row=-4;row<=4;row++){
      const first=at+row*width-4;
      for(let i=first;i<first+9;i++)diff+=Math.abs(a[i]-b[i+offset]);
    }
    if(!x&&!y)still=diff;
    if(diff<best){best=diff;dx=x;dy=y;}
  }
  // Ignore textureless patches and poor matches.
  return still>200&&best<still*.75&&best<1000?[dx,dy]:[0,0];
}
export function motion(a,b){
  const xs=[],ys=[];
  for(const lens of [0,1]){
    for(const x of [32,48,64])for(const y of [32,48,64]){
      const [dx,dy]=displacement(a,b,y*width+x+lens*side);
      xs.push(dx);ys.push(lens===0?-dy:dy);
    }
  }
  const scale=Math.PI*194/180/side;
  return [median(xs)*scale,median(ys)*scale];
}

export function smoother(){
  const surface=document.createElement('canvas');
  surface.width=width;surface.height=side;
  const ctx=surface.getContext('2d',{willReadFrequently:true});
  let previous,lastTime=0;
  const correction=[0,0];
  return video=>{
    const dt=video.currentTime-lastTime;
    if(previous&&dt>=0&&dt<.03)return correction;
    ctx.drawImage(video,0,0,width,side);
    const pixels=ctx.getImageData(0,0,width,side).data;
    const next=new Uint8Array(width*side);
    for(let i=0;i<next.length;i++)next[i]=pixels[4*i+1];
    if(previous&&dt>0&&dt<.15){
      const shift=motion(previous,next);
      for(let axis=0;axis<2;axis++)
        correction[axis]=clamp((correction[axis]+shift[axis])*Math.exp(-dt/.21),.13);
    }else correction.fill(0);
    previous=next;lastTime=video.currentTime;
    return correction;
  };
}
