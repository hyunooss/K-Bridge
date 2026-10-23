package workplace;

import java.time.Instant;
import java.util.*;

/** The team's fixed naming catalogue and rules, not an invented Hanja interpretation. */
final class KoreanNames {
    static final Map<String,String> SURNAMES=catalogue("김:Kim,이:Lee,박:Park,최:Choi,정:Jung,강:Kang,조:Cho,윤:Yoon,장:Jang,임:Lim");
    static final Map<String,String> GIVEN=catalogue("도윤:Doyun,이준:Ijun,하준:Hajun,시우:Siu,도현:Dohyeon,태오:Taeo,이안:Ian,서준:Seojun,선우:Seonu,은우:Eunu,한결:Hangyeol,한솔:Hansol,보람:Boram,누리:Nuri,가온:Gaon,서아:Seoa,서윤:Seoyun,하린:Harin,이서:Iseo,하윤:Hayun,지안:Jian,지유:Jiyu,아윤:Ayun,시아:Sia,윤서:Yunseo,사랑:Sarang,하늘:Haneul,슬기:Seulgi,아름:Areum,나래:Narae");
    static final Map<String,String> MEANINGS=Map.of("한결","steadfast","한솔","great pine","보람","worthwhile reward","누리","the world","가온","center","사랑","love","하늘","sky","슬기","wisdom","아름","beauty","나래","wings");
    static final Set<String> CATEGORIES=Set.of("culture","nature","food","experience");
    static final List<String> NAME_CATEGORIES=List.of("culture","nature","food");
    record Choice(String surname,String givenName,Instant startedAt,long startSequence) {}
    record Visit(String category,long sequence,Instant recordedAt) {}

    private static Map<String,String> catalogue(String input) {
        Map<String,String> result=new LinkedHashMap<>();
        for(String pair:input.split(",")){String[] parts=pair.split(":");result.put(parts[0],parts[1]);}
        return Collections.unmodifiableMap(result);
    }
    static void validate(String surname,String givenName) {
        if(!SURNAMES.containsKey(surname) || !GIVEN.containsKey(givenName))throw new SimpleAuthServer.ApiError(422,"unknown_korean_name");
        if(surname.equals("이") && Set.of("이준","이서","이안").contains(givenName))throw new SimpleAuthServer.ApiError(422,"name_combination_not_allowed");
    }

    static Map<String,Object> state(Choice choice,List<Visit> visits) {
        Map<String,Visit> first=new HashMap<>();
        for(Visit visit:visits)if(visit.category()!=null && NAME_CATEGORIES.contains(visit.category()))first.merge(visit.category(),visit,(a,b)->a.sequence()<b.sequence()?a:b);
        Map<String,Boolean> progress=new LinkedHashMap<>();
        for(String category:NAME_CATEGORIES)progress.put(category,first.containsKey(category));
        boolean complete=choice!=null && first.size()==3;
        Instant completedAt=null,sealAt=null;
        if(complete) {
            long completionSequence=choice.startSequence();
            completedAt=choice.startedAt();
            for(Visit visit:first.values()) {
                completionSequence=Math.max(completionSequence,visit.sequence());
                if(visit.recordedAt().isAfter(completedAt))completedAt=visit.recordedAt();
            }
            Visit seal=null;
            for(Visit visit:visits)if("experience".equals(visit.category()) && visit.sequence()>completionSequence && (seal==null || visit.sequence()<seal.sequence()))seal=visit;
            if(seal!=null)sealAt=seal.recordedAt();
        }
        Map<String,Object> out=new LinkedHashMap<>();
        out.put("surname",choice==null?null:choice.surname());out.put("given_name",choice==null?null:choice.givenName());
        out.put("korean_name",choice==null?null:choice.surname()+choice.givenName());
        out.put("korean_name_roman",choice==null?null:SURNAMES.get(choice.surname())+" "+GIVEN.get(choice.givenName()));
        out.put("meaning",choice==null?null:MEANINGS.get(choice.givenName()));
        out.put("started_at",choice==null?null:choice.startedAt().toString());
        out.put("locked",complete);out.put("completed_at",completedAt==null?null:completedAt.toString());
        out.put("seal_earned",sealAt!=null);out.put("seal_earned_at",sealAt==null?null:sealAt.toString());
        out.put("progress",progress);out.put("progress_count",first.size());
        out.put("completed_categories",NAME_CATEGORIES.stream().filter(first::containsKey).toList());
        return out;
    }
}
