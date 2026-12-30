export async function readCheck(response,update){
  const reader=response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer='';
  try{
    for(;;){
      const {value,done}=await reader.read();
      const lines=(buffer+(value||'')).split('\n');
      buffer=done?'':lines.pop();
      for(const line of lines){
        if(!line.trim())continue;
        const row=JSON.parse(line);
        if(row.error)return {error:row.error};
        if(row.result)return {result:row.result};
        update(row);
      }
      if(done)throw Error('Incomplete check');
    }
  }finally{
    reader.cancel().catch(()=>{});
  }
}
