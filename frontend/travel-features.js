/* Pure transformations; account ownership, completion and locking remain server decisions. */
(function(root){
 'use strict';
 const categories=['culture','nature','food'];
 function recommendSurname(englishName,data){const initial=String(englishName||'').trim().charAt(0).toUpperCase();return data.surnames.find(item=>item.initials.includes(initial)&&initial)||data.surnames.find(item=>item.name==='임');}
 function validName(surname,givenName,data){return data.surnames.some(item=>item.name===surname)&&data.givenNames.some(item=>item.name===givenName)&&!(surname==='이'&&['이준','이서','이안'].includes(givenName));}
 function namePreview(surname,givenName,data){const family=data.surnames.find(item=>item.name===surname),given=data.givenNames.find(item=>item.name===givenName);return {korean:(family?.name||'')+(given?.name||''),roman:[family?.roman,given?.roman].filter(Boolean).join(' '),meaning:given?.meaning||null,meaning_ko:given?.meaning_ko||null};}
 function progressFromStamps(stamps){const found=new Set((stamps||[]).filter(item=>item?.place_id).map(item=>item.category));return Object.fromEntries(categories.map(category=>[category,found.has(category)]));}
 function nameSlots(state){const name=Array.from(state?.korean_name||'');return categories.map((category,index)=>({category,character:name[index]||'',earned:state?.progress?.[category]===true}));}
 function cleanPlace(place){
  if(!place||place.id===undefined||place.id===null||!String(place.id).trim())return null;
  const lat=place.latitude,lon=place.longitude,coordinates=typeof lat==='number'&&Number.isFinite(lat)&&Math.abs(lat)<=90&&typeof lon==='number'&&Number.isFinite(lon)&&Math.abs(lon)<=180;
  return {id:String(place.id),name:String(place.name||place.name_en||place.id),name_en:String(place.name_en||''),category:String(place.category||''),address:String(place.address||''),latitude:coordinates?lat:null,longitude:coordinates?lon:null,source_url:typeof place.source_url==='string'&&/^https?:\/\//i.test(place.source_url)?place.source_url:''};
 }
 function mergePlaces(existing,added,limit=20){const seen=new Set(),places=[];let overflow=0;for(const raw of [...existing,...added]){const place=cleanPlace(raw);if(!place||seen.has(place.id))continue;seen.add(place.id);if(places.length>=limit){overflow++;continue;}places.push(place);}return {places,overflow};}
 function movePlace(places,index,delta){const next=places.slice(),target=index+delta;if(index<0||index>=next.length||target<0||target>=next.length)return next;const [place]=next.splice(index,1);next.splice(target,0,place);return next;}
 const api=Object.freeze({recommendSurname,validName,namePreview,progressFromStamps,nameSlots,cleanPlace,mergePlaces,movePlace});root.KBridgeTravel=api;if(typeof module!=='undefined'&&module.exports)module.exports=api;
})(typeof window!=='undefined'?window:globalThis);
