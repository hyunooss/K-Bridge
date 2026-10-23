/* Leaflet is a local, pinned dependency. No location permission or geocoding is used. */
(function(root){
 'use strict';
 function coordinates(place){
  const lat=place?.latitude,lon=place?.longitude;
  return typeof lat==='number'&&typeof lon==='number'&&Number.isFinite(lat)&&Number.isFinite(lon)&&lat>=-90&&lat<=90&&lon>=-180&&lon<=180?[lat,lon]:null;
 }
 function destination(place){return coordinates(place)?.join(',')||[place?.name,place?.address].filter(Boolean).join(' ');}
 function directionsUrl(place,previous){
  const to=destination(place);if(!to)return '';
  const query=new URLSearchParams({api:'1',destination:to});
  if(previous&&destination(previous))query.set('origin',destination(previous));
  return 'https://www.google.com/maps/dir/?'+query.toString();
 }
 function segments(places){
  const result=[];let current=[];
  for(const place of places){const point=coordinates(place);if(point)current.push(point);else{if(current.length>1)result.push(current);current=[];}}
  if(current.length>1)result.push(current);return result;
 }
 const maps=new WeakMap();
 root.KBridgeMapUtils={coordinates,directionsUrl,segments};
 root.KBridgeRouteMap={
  props:{places:{type:Array,default:()=>[]},language:{type:String,default:'en'}},
  data(){return {mapUnavailable:false,tileUnavailable:false};},
  computed:{
   isKorean(){return this.language==='ko';},
   located(){return this.places.filter(place=>coordinates(place));},
   missing(){return this.places.filter(place=>!coordinates(place));}
  },
  mounted(){this.$nextTick(()=>this.renderMap());},
  watch:{places:{deep:true,handler(){this.$nextTick(()=>this.renderMap());}},language(){this.$nextTick(()=>this.renderMap());}},
  beforeUnmount(){const state=maps.get(this);if(state){state.observer?.disconnect();state.map.remove();maps.delete(this);}},
  methods:{
   placeLabel(place){return this.isKorean?(place.name||place.name_en):(place.name_en||place.name);},
   directions(place,index){return directionsUrl(place,index>0?this.places[index-1]:null);},
   hasCoordinates(place){return !!coordinates(place);},
   renderMap(){
    if(!this.$refs.canvas)return;
    const L=root.L;
    if(!L){this.mapUnavailable=true;return;}
    let state=maps.get(this);
    if(!state){
     const map=L.map(this.$refs.canvas,{scrollWheelZoom:false,attributionControl:true});
     map.setView([37.54,126.99],12);
     L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
      maxZoom:19,referrerPolicy:'strict-origin-when-cross-origin',
      attribution:'&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors'
     }).on('tileerror',()=>{this.tileUnavailable=true;}).addTo(map);
     const layers=L.layerGroup().addTo(map);
     const observer=typeof ResizeObserver==='function'?new ResizeObserver(()=>map.invalidateSize({pan:false})):null;
     observer?.observe(this.$refs.canvas);state={map,layers,observer};maps.set(this,state);
    }
    state.layers.clearLayers();
    for(const [index,place] of this.places.entries()){
     const point=coordinates(place);if(!point)continue;
     const marker=L.marker(point,{title:(index+1)+'. '+this.placeLabel(place),
      icon:L.divIcon({className:'route-number-pin',html:'<span>'+String(index+1)+'</span>',iconSize:[34,34],iconAnchor:[17,17]})});
     // Catalog names are untrusted text. Never concatenate them into popup HTML.
     const popup=document.createElement('div');popup.className='route-map-popup';
     const title=document.createElement('strong');title.textContent=(index+1)+'. '+this.placeLabel(place);popup.appendChild(title);
     const address=document.createElement('p');address.textContent=place.address||'';popup.appendChild(address);
     marker.bindPopup(popup).addTo(state.layers);
    }
    for(const points of segments(this.places))L.polyline(points,{color:'var(--indigo)',weight:3,dashArray:'7 9',opacity:.85}).addTo(state.layers);
    const points=this.located.map(coordinates);
    state.map.invalidateSize({pan:false});
    if(points.length===1)state.map.setView(points[0],15);
    else if(points.length>1)state.map.fitBounds(L.latLngBounds(points),{padding:[35,35],maxZoom:15});
   }
  },
  template:`<section class="route-map-block" :aria-label="isKorean?'방문 순서 지도':'Visit order map'">
   <p class="route-map-explanation">{{isKorean?'지도 번호와 점선은 선택한 방문 순서예요. 실제 이동 경로나 최적 교통편을 뜻하지 않아요.':'Numbers and dotted lines show your chosen visit order, not actual roads or an optimized route.'}}</p>
   <div ref="canvas" class="route-map-canvas" :class="{'no-located-places':!located.length}" :aria-label="isKorean?'선택한 장소 위치 지도':'Map of selected places'"></div>
   <p v-if="mapUnavailable||tileUnavailable" class="route-map-warning" role="status">{{isKorean?'배경 지도를 불러오지 못했어요. 아래 장소 목록과 길찾기 링크를 이용해 주세요.':'The background map is unavailable. Use the place list and directions links below.'}}</p>
   <p v-if="missing.length" class="route-map-warning">{{isKorean?'위치 좌표가 없는 장소는 지도에 표시하지 않아요: ':'Places without verified coordinates are not pinned: '}}{{missing.map(placeLabel).join(', ')}}</p>
   <ol class="route-map-links"><li v-for="(place,index) in places" :key="place.id||index"><span class="route-map-stop">{{index+1}}</span><span><strong>{{placeLabel(place)}}</strong><small>{{place.address}}</small></span><a v-if="directions(place,index)" :href="directions(place,index)" target="_blank" rel="noopener noreferrer">{{isKorean?'길찾기 ↗':'Directions ↗'}}</a></li></ol>
  </section>`
 };
})(typeof window==='undefined'?globalThis:window);
