package workplace;

import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.util.*;

/** Resolve stamp metadata from the approved RAG catalogue, never caller-supplied categories. */
final class PlaceClient {
    private static final HttpClient HTTP=HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).followRedirects(HttpClient.Redirect.NEVER).build();
    // RAG validates sessions back through Java. Reserve Java worker capacity for
    // that check instead of letting every worker wait on a RAG lookup.
    private static final java.util.concurrent.Semaphore LOOKUPS=new java.util.concurrent.Semaphore(4);
    static Map<String,Object> get(String placeId,String accessToken)throws Exception {
        String base=SimpleAuthServer.env("RAG_BASE_URL","http://127.0.0.1:8011").replaceAll("/+$","");
        HttpRequest request=HttpRequest.newBuilder(URI.create(base+"/places/"+placeId)).timeout(Duration.ofSeconds(8)).header("Authorization","Bearer "+accessToken).GET().build();
        HttpResponse<String> response;
        if(!LOOKUPS.tryAcquire())throw new SimpleAuthServer.ApiError(503,"place_catalog_busy");
        try{response=HTTP.send(request,HttpResponse.BodyHandlers.ofString());}
        catch(InterruptedException e){Thread.currentThread().interrupt();throw new SimpleAuthServer.ApiError(503,"place_catalog_unavailable");}
        catch(java.io.IOException e){throw new SimpleAuthServer.ApiError(503,"place_catalog_unavailable");}
        finally{LOOKUPS.release();}
        if(response.statusCode()==404)throw new SimpleAuthServer.ApiError(422,"unknown_place");
        if(response.statusCode()==422)throw new SimpleAuthServer.ApiError(422,"invalid_place_id");
        if(response.statusCode()==401)throw new SimpleAuthServer.ApiError(401,"unauthorized");
        if(response.statusCode()!=200)throw new SimpleAuthServer.ApiError(503,"place_catalog_unavailable");
        try {
            Map<?,?> source=SimpleAuthServer.JSON.readValue(response.body(),Map.class);
            if(!placeId.equals(source.get("id")) || !(source.get("category") instanceof String category) || !KoreanNames.CATEGORIES.contains(category) || !(source.get("name") instanceof String name) || name.isBlank() || name.length()>200)throw new IllegalArgumentException();
            Object english=source.get("name_en");
            if(english!=null && (!(english instanceof String)||((String)english).length()>200))throw new IllegalArgumentException();
            return Map.of("category",category,"name",name,"name_en",english==null?"":english);
        }catch(Exception e){throw new SimpleAuthServer.ApiError(503,"invalid_place_catalog_response");}
    }
}
