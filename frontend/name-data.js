/* Fixed game choices. Meanings are supplied only for the named native-Korean choices. */
(function(root){
 'use strict';
 const surnames=[['김','Kim','KGQ'],['이','Lee','LRIE'],['박','Park','PBFV'],['최','Choi','C'],['정','Jung','J'],['강','Kang','KG'],['조','Cho','C'],['윤','Yoon','YU'],['장','Jang','J'],['임','Lim','']].map(([name,roman,initials])=>({name,roman,initials,share2015:({'김':21.5,'이':14.7,'박':8.4})[name]??null}));
 const boys=[['도윤','Doyun'],['이준','Ijun'],['하준','Hajun'],['시우','Siu'],['도현','Dohyeon'],['태오','Taeo'],['이안','Ian'],['서준','Seojun'],['선우','Seonu'],['은우','Eunu'],['한결','Hangyeol','steadfast','한결같음'],['한솔','Hansol','great pine','큰 소나무'],['보람','Boram','worthwhile reward','보람'],['누리','Nuri','the world','세상'],['가온','Gaon','center','가운데']];
 const girls=[['서아','Seoa'],['서윤','Seoyun'],['하린','Harin'],['이서','Iseo'],['하윤','Hayun'],['지안','Jian'],['지유','Jiyu'],['아윤','Ayun'],['시아','Sia'],['윤서','Yunseo'],['사랑','Sarang','love','사랑'],['하늘','Haneul','sky','하늘'],['슬기','Seulgi','wisdom','슬기'],['아름','Areum','beauty','아름다움'],['나래','Narae','wings','날개']];
 const givenNames=[...boys.map(row=>[...row,'boy']),...girls.map(row=>[...row,'girl'])].map(row=>({name:row[0],roman:row[1],meaning:row.length===5?row[2]:null,meaning_ko:row.length===5?row[3]:null,group:row.at(-1)}));
 const data=Object.freeze({surnames:Object.freeze(surnames),givenNames:Object.freeze(givenNames)});
 root.KBridgeNameData=data;
 if(typeof module!=='undefined'&&module.exports)module.exports=data;
})(typeof window!=='undefined'?window:globalThis);
