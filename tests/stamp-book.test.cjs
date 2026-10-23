const test=require('node:test');
const assert=require('node:assert/strict');
const {computeStampBook}=require('../frontend/stamp-book.js');
const panel=require('../frontend/stamp-book-panel.js');
const chosen={korean_name:'김하늘',korean_name_roman:'Kim Haneul',seal_earned:false,completed_at:null};
const stamp=(place_id,category)=>({place_id,category});
const three=[stamp('museum','culture'),stamp('park','nature'),stamp('restaurant','food')];
const completed={...chosen,locked:true,completed_at:'2026-10-23T03:00:00Z'};

test('empty and unset name states never invent progress or a name',()=>{
 const book=computeStampBook([],{});
 assert.equal(book.count,0);assert.equal(book.total,4);assert.equal(book.hasName,false);assert.equal(book.next,'choose_name');
 assert.deepEqual(book.slots.map(x=>x.id),['culture','nature','food','festival']);
 assert.deepEqual(book.slots.map(x=>x.earned),[false,false,false,false]);
 assert.equal(computeStampBook(null,null).stampCount,0);
});
test('categories fill fixed name positions regardless of visit order',()=>{
 const book=computeStampBook([stamp('dinner','food'),stamp('museum','culture')],chosen);
 assert.equal(book.count,2);assert.equal(book.next,'nature');assert.equal(book.roman,'Kim Haneul');
 assert.deepEqual(book.slots.map(x=>[x.character,x.earned]),[['김',true],['하',false],['늘',true],['',false]]);
});
test('duplicate places and duplicate categories never add extra slots',()=>{
 const book=computeStampBook([stamp('p1','nature'),stamp('p1','nature'),stamp('p2','nature')],chosen);
 assert.equal(book.count,1);assert.equal(book.counts.nature,2);assert.equal(book.stampCount,2);
});
test('legacy and unsupported festival categories are not treated as approved visits',()=>{
 const book=computeStampBook([stamp('legacy',null),stamp('made-up','festival'),{},null],chosen);
 assert.equal(book.count,0);assert.equal(book.legacyCount,2);assert.equal(book.stampCount,0);
});
test('collected categories remain visible without a name but cannot unlock the seal',()=>{
 const book=computeStampBook([...three,stamp('event','experience')],{seal_earned:true,completed_at:completed.completed_at});
 assert.equal(book.count,3);assert.equal(book.hasName,false);assert.equal(book.sealEarned,false);assert.equal(book.next,'choose_name');
});
test('experience recorded before name completion does not fill the final slot',()=>{
 const book=computeStampBook([stamp('early','experience'),...three],completed);
 assert.equal(book.count,3);assert.equal(book.slots[3].category,'experience');assert.equal(book.slots[3].earned,false);assert.equal(book.next,'festival');
 assert.equal(computeStampBook([...three,stamp('event','experience')],{...chosen,seal_earned:true}).count,3);
});
test('only server-confirmed completion unlocks the experience slot, including same-instant visits',()=>{
 const visits=[...three,stamp('event','experience')].map(s=>({...s,recorded_at:completed.completed_at}));
 const book=computeStampBook(visits,{...completed,seal_earned:true});
 assert.equal(book.count,4);assert.equal(book.complete,true);assert.equal(book.next,'complete');
 assert.equal(computeStampBook(three,{...completed,seal_earned:true}).count,3);
});
test('pure calculation does not modify input arrays, objects, or server progress',()=>{
 const visits=Object.freeze(three.map(s=>Object.freeze({...s}))),state=Object.freeze({...completed,progress:Object.freeze({culture:false,nature:false,food:false})});
 assert.equal(computeStampBook(visits,state).count,3);assert.equal(state.progress.culture,false);
});
test('slots expose real place labels and use the latest eligible experience for the final stamp',()=>{
 const visits=[
  {...stamp('old-event','experience'),name:'이전 체험',name_en:'Earlier experience',visit_sequence:1},
  {...stamp('museum','culture'),name:'국립중앙박물관',name_en:'National Museum',visit_sequence:2},
  {...stamp('park','nature'),name:'공원',visit_sequence:3},
  {...stamp('food','food'),name:'음식점',visit_sequence:4},
  {...stamp('new-event','experience'),name:'새 체험',name_en:'New experience',visit_sequence:5}
 ];
 const waiting=computeStampBook(visits,completed);
 assert.equal(waiting.slots[3].placeName,'');
 const book=computeStampBook(visits,{...completed,seal_earned:true});
 assert.equal(book.slots[0].placeName,'국립중앙박물관');assert.equal(book.slots[0].placeNameEn,'National Museum');
 assert.equal(book.slots[3].placeName,'새 체험');assert.equal(book.slots[3].placeNameEn,'New experience');
 assert.deepEqual(book.slots.map(s=>s.glyph),['김','하','늘','印']);assert.ok(book.slots.every(s=>s.done===s.earned));
});
function observer(){
 const vm={...panel.data(),...panel.methods};
 const observe=(stamps,name=chosen,extra={})=>vm.observeBook({loading:false,error:'',book:computeStampBook(stamps,name),...extra});
 const stop=()=>panel.beforeUnmount.call(vm);
 return {vm,observe,stop};
}
test('initial data and load completion do not animate existing awards',()=>{
 const {vm,observe,stop}=observer();
 try{observe(three);assert.deepEqual(vm.highlighted,[]);assert.equal(vm.announcement,null);
 observe([],chosen,{loading:true});observe([...three,stamp('event','experience')],{...completed,seal_earned:true});
 assert.deepEqual(vm.highlighted,[]);assert.equal(vm.announcement,null);}finally{stop();}
});
test('sequential stamp and name refreshes announce each newly earned slot once',()=>{
 const {vm,observe,stop}=observer();
 try{
  observe(three.slice(0,2));observe(three);assert.deepEqual(vm.highlighted,['food']);
  const thirdNotice=vm.announcement;observe(three,completed);assert.equal(vm.announcement,thirdNotice);
  const four=[...three,stamp('event','experience')];observe(four,completed);assert.equal(vm.announcement,thirdNotice);
  observe(four,{...completed,seal_earned:true});assert.deepEqual(vm.highlighted,['festival']);
  const sealNotice=vm.announcement;observe(four,{...completed,seal_earned:true});assert.equal(vm.announcement,sealNotice);
 }finally{stop();}
});
test('a new place in an earned category announces a record without awarding a slot',()=>{
 const {vm,observe,stop}=observer();
 try{observe([stamp('park1','nature')]);observe([stamp('park1','nature'),stamp('park2','nature')]);
 assert.deepEqual(vm.highlighted,[]);assert.deepEqual(vm.announcement,{type:'duplicate',categories:['nature']});
 }finally{stop();}
});
test('component exposes only parent-managed actions and all four UI languages',()=>{
 assert.deepEqual(panel.emits,['open-name','retry']);
 for(const lang of ['ko','en','ja','zh']){const copy=panel.computed.copy.call({lang});assert.ok(copy.title&&copy.festival&&copy.retry);}
 assert.match(panel.template,/aria-live="polite"/);assert.match(panel.template,/v-for="n in 4"/);
});
test('new slot announcements read the unlocked name character instead of its category',()=>{
 const notice={type:'newStamp',slots:[{id:'nature',glyph:'하'}]};
 assert.equal(panel.computed.announcementText.call({announcement:notice,copy:panel.computed.copy.call({lang:'en'})}),'You unlocked 하.');
 assert.equal(panel.computed.announcementText.call({announcement:notice,copy:panel.computed.copy.call({lang:'ko'})}),'하 글자를 모았어요.');
 const seal={type:'newStamp',slots:[{id:'festival',glyph:'印'}]};
 assert.equal(panel.computed.announcementText.call({announcement:seal,copy:panel.computed.copy.call({lang:'en'})}),'You unlocked 印.');
});
