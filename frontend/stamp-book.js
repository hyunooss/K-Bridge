/* Pure display state. The server remains the authority for the final name seal. */
(function(root){
 'use strict';
 const definitions=Object.freeze([
  {id:'culture',category:'culture'},
  {id:'nature',category:'nature'},
  {id:'food',category:'food'},
  {id:'festival',category:'experience'}
 ]);
 function computeStampBook(stamps,koreanName){
  const state=koreanName&&typeof koreanName==='object'?koreanName:{};
  const name=typeof state.korean_name==='string'?state.korean_name.trim():'';
  const characters=Array.from(name);
  const counts={culture:0,nature:0,food:0,experience:0},seen=new Set(),records=[];
  let legacyCount=0;
  for(const stamp of Array.isArray(stamps)?stamps:[]){
   if(!stamp||!['string','number'].includes(typeof stamp.place_id))continue;
   const id=String(stamp.place_id).trim();
   if(!id||seen.has(id))continue;
   seen.add(id);
   if(!Object.prototype.hasOwnProperty.call(counts,stamp.category)){legacyCount++;continue;}
   counts[stamp.category]++;
   records.push({id,category:stamp.category,
    name:typeof stamp.name==='string'?stamp.name:'',nameEn:typeof stamp.name_en==='string'?stamp.name_en:'',
    sequence:Number.isFinite(stamp.visit_sequence)?stamp.visit_sequence:records.length
   });
  }
  const hasName=characters.length===3;
  const nameCount=['culture','nature','food'].filter(category=>counts[category]>0).length;
  const completedAt=typeof state.completed_at==='string'&&Number.isFinite(Date.parse(state.completed_at))?state.completed_at:null;
  // An early experience must never fill the fourth slot. Do not infer the
  // sequence from timestamps: two valid visits may share the same instant.
  const sealEarned=hasName&&nameCount===3&&counts.experience>0&&state.seal_earned===true&&completedAt!==null;
  const slots=definitions.map((definition,index)=>{
   const matches=records.filter(record=>record.category===definition.category).sort((a,b)=>a.sequence-b.sequence);
   // The latest experience is after the completion boundary when the server
   // confirms a seal. Do not label it with an earlier, ineligible experience.
   const place=index===3?(sealEarned?matches.at(-1):null):matches[0];
   const character=index<3&&hasName?characters[index]:'';
   const earned=index<3?counts[definition.category]>0:sealEarned;
   return {...definition,character,glyph:character||['文','山','食','印'][index],earned,done:earned,
    count:counts[definition.category],placeName:place?.name||'',placeNameEn:place?.nameEn||''};
  });
  const count=slots.filter(slot=>slot.earned).length;
  const next=hasName?(slots.find(slot=>!slot.earned)?.id||'complete'):'choose_name';
  return {
   hasName,koreanName:hasName?name:'',roman:hasName&&typeof state.korean_name_roman==='string'?state.korean_name_roman:'',
   meaning:hasName&&typeof state.meaning==='string'?state.meaning:'',
   slots,count,total:4,nameCount,completedAt,sealEarned,complete:count===4,next,
   counts,records,stampCount:records.length,legacyCount
  };
 }
 const api=Object.freeze({computeStampBook});
 root.KBridgeStampBook=api;
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
})(typeof window!=='undefined'?window:globalThis);
