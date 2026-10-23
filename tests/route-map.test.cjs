const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');const vm=require('node:vm');const path=require('node:path');
const context={window:{},URLSearchParams};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/route-map.js'),'utf8'),context);
const utils=context.window.KBridgeMapUtils;
test('unknown/partial/invalid coordinates never become an invented pin',()=>{
 for(const p of [{},{latitude:null,longitude:null},{latitude:'37.5',longitude:127},{latitude:NaN,longitude:127},{latitude:91,longitude:127},{latitude:37.5,longitude:181},{latitude:37.5}])assert.equal(utils.coordinates(p),null);
 assert.deepEqual(Array.from(utils.coordinates({latitude:37.5,longitude:127})),[37.5,127]);
});
test('a missing-coordinate stop breaks the visit-order line',()=>{
 const p=(n)=>({latitude:37+n/10,longitude:127});
 const segments=JSON.parse(JSON.stringify(utils.segments([p(1),p(2),{},p(3),p(4)])));
 assert.deepEqual(segments,[[[37.1,127],[37.2,127]],[[37.3,127],[37.4,127]]]);
});
test('directions use URL-encoded destination data and cannot inject a URL parameter',()=>{
 const link=new URL(utils.directionsUrl({name:'공원&origin=evil',address:'서울'},{name:'출발지'}));
 assert.equal(link.origin,'https://www.google.com');assert.equal(link.searchParams.get('destination'),'공원&origin=evil 서울');assert.equal(link.searchParams.get('origin'),'출발지');assert.equal(link.searchParams.get('api'),'1');
 assert.equal(utils.directionsUrl({}), '');
});
