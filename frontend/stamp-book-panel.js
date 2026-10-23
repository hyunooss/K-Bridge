/* Vue 3 runtime component: props in, two UI events out, no API or storage access. */
(function(root){
 'use strict';
 const messages={
  ko:{eyebrow:'나의 여행 기록',title:'나의 도장첩',count:'모은 도장',culture:'문화 장소',nature:'자연·공원',food:'음식점',festival:'체험·축제',earned:'모았어요',empty:'아직이에요',unnamed:'한국 이름을 만들고 여행의 순간을 한 글자씩 모아 보세요.',choose:'한국 이름 만들기',open:'이름과 도장 자세히 보기',zero:'추천받은 장소에서 “스탬프 찍기”를 누르면 여기에 모여요.',next:'다음에 할 일',chooseNext:'한국 이름을 먼저 골라 주세요. 이미 모은 기록도 이어져요.',visitNext:'{category}에서 스탬프를 모아 보세요.',experienceNext:'이름을 완성했어요. 이제 새로운 체험·축제 스탬프를 모으면 이름 도장이 완성돼요.',complete:'네 도장을 모두 모았어요. 이름 도장을 확인해 보세요.',newStamp:'{category} 도장을 새로 모았어요.',duplicate:'{category} 방문 기록이 추가됐어요. 같은 종류의 도장은 한 칸으로 모아요.',note:'직접 남긴 여행 기록이며 실제 방문 인증은 아니에요.',legacy:'이전 기록은 이름 스탬프 화면에서 장소와 연결할 수 있어요.',loading:'도장첩을 불러오는 중이에요.',error:'도장첩을 불러오지 못했어요. 다시 시도해 주세요.',retry:'다시 불러오기'},
  en:{eyebrow:'MY TRAVEL RECORDS',title:'My stamp book',count:'Stamps collected',culture:'Culture',nature:'Nature & parks',food:'Food',festival:'Experiences & festivals',earned:'Collected',empty:'Not yet',unnamed:'Choose a Korean name and collect its characters as you explore.',choose:'Make my Korean name',open:'View my name and stamps',zero:'Use “Add my stamp” on a recommended place to collect a record here.',next:'Your next step',chooseNext:'Choose your Korean name first. Your collected records will carry over.',visitNext:'Collect a stamp at a {category} place.',experienceNext:'Your name is complete. Collect a new experience or festival stamp to earn your name seal.',complete:'All four stamps are yours. Take a look at your name seal.',newStamp:'New stamp collected: {category}.',duplicate:'Another {category} record was added. Each category fills one slot.',note:'Your own travel records, not verified proof of a visit.',legacy:'You can link older records to places on the name stamp page.',loading:'Loading your stamp book.',error:'Your stamp book could not load. Please try again.',retry:'Try again'},
  ja:{eyebrow:'旅の記録',title:'私のスタンプ帳',count:'集めたスタンプ',culture:'文化スポット',nature:'自然・公園',food:'飲食店',festival:'体験・祭り',earned:'獲得済み',empty:'未獲得',unnamed:'韓国の名前を作って、旅の思い出を一文字ずつ集めましょう。',choose:'韓国の名前を作る',open:'名前とスタンプを見る',zero:'おすすめスポットの「スタンプを追加」で、ここに記録が集まります。',next:'次のステップ',chooseNext:'まず韓国の名前を選びましょう。すでに集めた記録も引き継がれます。',visitNext:'{category}でスタンプを集めましょう。',experienceNext:'名前が完成しました。新しい体験・祭りのスタンプで名前の印章を獲得できます。',complete:'4つのスタンプが揃いました。名前の印章を確認しましょう。',newStamp:'{category}のスタンプを獲得しました。',duplicate:'{category}の記録を追加しました。同じ種類は1つの枠にまとまります。',note:'自分で残す旅の記録であり、訪問を証明するものではありません。',legacy:'以前の記録は名前スタンプ画面でスポットに関連付けられます。',loading:'スタンプ帳を読み込み中です。',error:'スタンプ帳を読み込めませんでした。もう一度お試しください。',retry:'再読み込み'},
  zh:{eyebrow:'我的旅行记录',title:'我的印章册',count:'已收集印章',culture:'文化景点',nature:'自然·公园',food:'餐饮',festival:'体验·节庆',earned:'已收集',empty:'尚未收集',unnamed:'选择一个韩文名字，在旅行中逐字收集美好回忆。',choose:'创建韩文名字',open:'查看名字和印章',zero:'在推荐地点点击“添加印章”，记录就会显示在这里。',next:'下一步',chooseNext:'请先选择韩文名字。已收集的记录也会保留。',visitNext:'去{category}收集印章吧。',experienceNext:'名字已完成。再收集一个新的体验或节庆印章，即可获得名字印章。',complete:'四个印章都已集齐。去看看你的名字印章吧。',newStamp:'新获得{category}印章。',duplicate:'已添加一条{category}记录。同类印章只占一个格子。',note:'这是自己填写的旅行记录，并非实际到访证明。',legacy:'可以在名字印章页面将旧记录关联到地点。',loading:'正在加载印章册。',error:'无法加载印章册，请重试。',retry:'重新加载'}
 };
 const fill=(text,value)=>text.replace('{category}',value);
 Object.assign(messages.ko,{title:'도장첩',unlock:'{glyph} 글자 받기',newStamp:'{glyph} 글자를 모았어요.',newSeal:'印 도장을 모았어요.'});
 Object.assign(messages.en,{title:'Stamp book',unlock:'Unlocks {glyph}',newStamp:'You unlocked {glyph}.',newSeal:'You unlocked 印.'});
 Object.assign(messages.ja,{unlock:'{glyph}を集める',newStamp:'{glyph}を獲得しました。',newSeal:'印のスタンプを獲得しました。'});
 Object.assign(messages.zh,{unlock:'解锁{glyph}',newStamp:'你解锁了{glyph}。',newSeal:'你解锁了印。'});
 const component={
  name:'KBridgeStampBookPanel',
  props:{stamps:{type:Array,default:()=>[]},koreanName:{type:Object,default:()=>({})},loading:{type:Boolean,default:false},error:{type:String,default:''},lang:{type:String,default:'en'}},
  emits:['open-name','retry'],
  data(){return {hasBaseline:false,previousBook:null,highlighted:[],announcement:null,highlightTimer:null};},
  computed:{
   copy(){return messages[this.lang]||messages.en;},
   book(){return root.KBridgeStampBook.computeStampBook(this.stamps,this.koreanName);},
   observation(){return {loading:this.loading,error:this.error,book:this.book};},
   nextText(){if(this.book.next==='choose_name')return this.copy.chooseNext;if(this.book.next==='complete')return this.copy.complete;if(this.book.next==='festival')return this.copy.experienceNext;return fill(this.copy.visitNext,this.copy[this.book.next]);},
   announcementText(){
    if(!this.announcement)return '';
    if(this.announcement.type==='newStamp')return this.announcement.slots.map(slot=>slot.id==='festival'?this.copy.newSeal:this.copy.newStamp.replace('{glyph}',slot.glyph)).join(' ');
    return fill(this.copy.duplicate,this.announcement.categories.map(id=>this.copy[id]).join(' · '));
   }
  },
  watch:{observation:{immediate:true,deep:true,handler(value){this.observeBook(value);}}},
  beforeUnmount(){clearTimeout(this.highlightTimer);},
  methods:{
   placeName(slot){return this.lang==='ko'?(slot.placeName||slot.placeNameEn):(slot.placeNameEn||slot.placeName);},
   slotState(slot){return slot.earned?this.copy.earned:this.book.hasName?this.copy.unlock.replace('{glyph}',slot.glyph):this.copy.empty;},
   observeBook({loading,error,book}){
    if(loading||error){this.hasBaseline=false;this.previousBook=null;this.highlighted=[];this.announcement=null;clearTimeout(this.highlightTimer);return;}
    if(!this.hasBaseline){this.previousBook=book;this.hasBaseline=true;return;}
    const previous=this.previousBook;this.previousBook=book;
    // The parent refreshes stamps, then the server name state. Award the first
    // three slots once, and the final slot only when the server confirms it.
    const added=book.slots.filter(slot=>slot.earned&&!previous.slots.find(old=>old.id===slot.id)?.earned).map(slot=>slot.id);
    if(added.length){
     clearTimeout(this.highlightTimer);this.highlighted=added;this.announcement={type:'newStamp',categories:added,slots:book.slots.filter(slot=>added.includes(slot.id)).map(slot=>({id:slot.id,glyph:slot.glyph}))};
     this.highlightTimer=setTimeout(()=>{this.highlighted=[];},280);
     return;
    }
    const repeated=book.slots.filter(slot=>slot.earned&&previous.slots.find(old=>old.id===slot.id)?.earned&&slot.count>previous.counts[slot.category]).map(slot=>slot.id);
    if(repeated.length)this.announcement={type:'duplicate',categories:repeated};
   }
  },
  template:`<section class="stamp-book-panel" :aria-label="copy.title" :aria-busy="loading">
   <div class="stamp-book-heading"><div><h2 class="stamp-book-title">{{copy.title}}</h2><p v-if="lang!=='en'" class="stamp-book-eyebrow" lang="en">Stamp book</p></div><span v-if="!loading&&!error" class="stamp-book-count" :aria-label="copy.count+': '+book.count+' / 4'">{{book.count}}<span> / 4</span></span></div>
   <template v-if="loading"><p class="stamp-book-loading" role="status">{{copy.loading}}</p><div class="stamp-book-grid" aria-hidden="true"><div v-for="n in 4" :key="n" class="stamp-book-skeleton"><span></span><i></i></div></div></template>
   <div v-else-if="error" class="stamp-book-error"><p role="alert">{{copy.error}}</p><button type="button" class="stamp-book-button" @click="$emit('retry')">{{copy.retry}}</button></div>
   <template v-else>
    <ul class="stamp-book-grid"><li v-for="slot in book.slots" :key="slot.id" class="stamp-book-slot" :class="{'is-earned':slot.earned,'is-new':highlighted.includes(slot.id)}"><span class="stamp-book-mark" aria-hidden="true">{{slot.glyph}}</span><strong>{{placeName(slot)||copy[slot.id]}}</strong><span class="stamp-book-slot-state">{{slotState(slot)}}</span></li></ul>
    <div v-if="book.hasName" class="stamp-book-name"><span class="stamp-book-name-label" lang="en">My Korean name</span><strong lang="ko" :aria-label="book.koreanName"><span v-for="slot in book.slots.slice(0,3)" :key="slot.id" :class="{'is-earned':slot.earned}" aria-hidden="true">{{slot.character}}</span></strong><p v-if="book.roman" lang="en">{{book.roman}}</p></div>
    <p v-else class="stamp-book-unnamed">{{copy.unnamed}}</p>
    <p v-if="!book.stampCount" class="stamp-book-zero">{{copy.zero}}</p>
    <div class="stamp-book-next"><strong>{{copy.next}}</strong><p>{{nextText}}</p></div>
    <p v-if="announcementText" class="stamp-book-update" aria-hidden="true">{{announcementText}}</p>
    <button type="button" class="stamp-book-button" @click="$emit('open-name')">{{book.hasName?copy.open:copy.choose}}</button>
    <p v-if="book.legacyCount" class="stamp-book-legacy">{{copy.legacy}}</p>
    <p class="stamp-book-note">{{copy.note}}</p>
   </template>
   <span class="stamp-book-live" role="status" aria-live="polite" aria-atomic="true">{{announcementText}}</span>
  </section>`
 };
 root.KBridgeStampBookPanel=component;
 if(typeof module!=='undefined'&&module.exports)module.exports=component;
})(typeof window!=='undefined'?window:globalThis);
