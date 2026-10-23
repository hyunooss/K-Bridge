package workplace;

import java.sql.*;
import java.util.*;

/** JDBC persistence for traveler records; this layer knows nothing about HTTP or JWT. */
final class TravelRepository {
    private final SimpleAuthServer.JdbcUserRepository users;
    TravelRepository(SimpleAuthServer.JdbcUserRepository users) { this.users = users; }

    void saveProfile(long owner, Map<String,Object> profile) throws Exception {
        try (Connection c = users.connection(); PreparedStatement s = c.prepareStatement(
                "INSERT INTO profiles(user_id,payload) VALUES(?,?) ON DUPLICATE KEY UPDATE payload=VALUES(payload)")) {
            s.setLong(1, owner); s.setString(2, SimpleAuthServer.JSON.writeValueAsString(profile)); s.executeUpdate();
        }
    }

    List<Map<String,Object>> courses(long owner) throws Exception {
        List<Map<String,Object>> items = new ArrayList<>();
        try (Connection c = users.connection(); PreparedStatement s = c.prepareStatement(
                "SELECT id,title,places,created_at FROM courses WHERE user_id=? ORDER BY id DESC LIMIT 100")) {
            s.setLong(1, owner);
            try (ResultSet r = s.executeQuery()) { while(r.next()) items.add(course(r)); }
        }
        return items;
    }

    boolean deleteCourse(long id, long owner) throws SQLException {
        try (Connection c = users.connection(); PreparedStatement s = c.prepareStatement(
                "DELETE FROM courses WHERE id=? AND user_id=?")) {
            s.setLong(1, id); s.setLong(2, owner); return s.executeUpdate() > 0;
        }
    }

    Map<String,Object> saveCourse(long owner, String title, List<Map<String,Object>> places) throws Exception {
        try (Connection c = users.connection()) {
            long id;
            try (PreparedStatement s = c.prepareStatement("INSERT INTO courses(user_id,title,places) VALUES(?,?,?)", Statement.RETURN_GENERATED_KEYS)) {
                s.setLong(1, owner); s.setString(2, title); s.setString(3, SimpleAuthServer.JSON.writeValueAsString(places)); s.executeUpdate();
                try (ResultSet r = s.getGeneratedKeys()) { r.next(); id = r.getLong(1); }
            }
            try (PreparedStatement s = c.prepareStatement("SELECT id,title,places,created_at FROM courses WHERE id=? AND user_id=?")) {
                s.setLong(1, id); s.setLong(2, owner);
                try (ResultSet r = s.executeQuery()) { r.next(); return course(r); }
            }
        }
    }

    Map<String,Object> updateCourse(long id,long owner,String title,List<Map<String,Object>> places)throws Exception {
        try(Connection c=users.connection()) {
            c.setAutoCommit(false);
            try {
                try(PreparedStatement s=c.prepareStatement("SELECT id FROM courses WHERE id=? AND user_id=? FOR UPDATE")) {
                    s.setLong(1,id);s.setLong(2,owner);
                    try(ResultSet r=s.executeQuery()){if(!r.next())throw new SimpleAuthServer.ApiError(404,"not_found");}
                }
                try(PreparedStatement s=c.prepareStatement("UPDATE courses SET title=?,places=? WHERE id=? AND user_id=?")) {
                    s.setString(1,title);s.setString(2,SimpleAuthServer.JSON.writeValueAsString(places));s.setLong(3,id);s.setLong(4,owner);s.executeUpdate();
                }
                try(PreparedStatement s=c.prepareStatement("SELECT id,title,places,created_at FROM courses WHERE id=? AND user_id=?")) {
                    s.setLong(1,id);s.setLong(2,owner);
                    try(ResultSet r=s.executeQuery()){r.next();Map<String,Object> result=course(r);c.commit();return result;}
                }
            }catch(Exception e){c.rollback();throw e;}
        }
    }

    private Map<String,Object> course(ResultSet r) throws Exception {
        return Map.of("id", r.getLong("id"), "title", r.getString("title"),
                "places", SimpleAuthServer.JSON.readValue(r.getString("places"), List.class),
                "created_at", r.getTimestamp("created_at").toInstant().toString());
    }

    private static final String REVIEW_FIELDS = "id,user_id,place_id,rating,comment,companion,is_demo,created_at,updated_at,place_name,place_name_en";

    Map<String,Object> reviews(String place, long viewer) throws Exception {
        List<Map<String,Object>> items = new ArrayList<>();
        Map<String,Object> summary = new LinkedHashMap<>();
        Map<String,Object> mine = null;
        String where = place == null ? "" : " WHERE place_id=?";
        try (Connection c = users.connection()) {
            try (PreparedStatement s = c.prepareStatement("SELECT " + REVIEW_FIELDS + " FROM reviews" + where + " ORDER BY id DESC LIMIT 200")) {
                if(place != null) s.setString(1, place);
                try (ResultSet r = s.executeQuery()) { while(r.next()) items.add(review(r, viewer)); }
            }
            try (PreparedStatement s = c.prepareStatement("SELECT COUNT(*),AVG(rating) FROM reviews" + where)) {
                if(place != null) s.setString(1, place);
                try (ResultSet r = s.executeQuery()) {
                    r.next(); summary.put("count", r.getInt(1)); summary.put("average", r.getObject(2) == null ? null : r.getDouble(2));
                }
            }
            // Independent owner query: an old review must remain available even
            // when 200 newer public reviews fill the list above.
            if(place != null) try (PreparedStatement s = c.prepareStatement("SELECT " + REVIEW_FIELDS + " FROM reviews WHERE user_id=? AND place_id=?")) {
                s.setLong(1, viewer);s.setString(2, place);
                try(ResultSet r=s.executeQuery()){if(r.next())mine=review(r,viewer);}
            }
        }
        Map<String,Object> result=new LinkedHashMap<>();
        result.put("items",items);result.put("summary",summary);result.put("my_review",mine);
        return result;
    }

    List<Map<String,Object>> myReviews(long owner) throws Exception {
        List<Map<String,Object>> items=new ArrayList<>();
        try(Connection c=users.connection();PreparedStatement s=c.prepareStatement("SELECT " + REVIEW_FIELDS + " FROM reviews WHERE user_id=? ORDER BY COALESCE(updated_at,created_at) DESC,id DESC LIMIT 200")) {
            s.setLong(1,owner);
            try(ResultSet r=s.executeQuery()){while(r.next())items.add(review(r,owner));}
        }
        // Legacy reviews have no display names. Only consult this owner's saved
        // courses; never read another user's private itinerary for enrichment.
        Map<String,Map<?,?>> names=new HashMap<>();
        for(Map<String,Object> course:courses(owner)) {
            Object places=course.get("places");
            if(places instanceof List<?>) for(Object value:(List<?>)places) {
                if(value instanceof Map<?,?> place && place.get("id") instanceof String) names.putIfAbsent((String)place.get("id"),place);
            }
        }
        for(Map<String,Object> item:items) {
            Map<?,?> place=names.get(item.get("place_id"));
            if(place!=null) {
                if(item.get("place_name").equals(item.get("place_id")) && place.get("name") instanceof String) item.put("place_name",place.get("name"));
                if(((String)item.get("place_name_en")).isEmpty() && place.get("name_en") instanceof String) item.put("place_name_en",place.get("name_en"));
            }
        }
        return items;
    }

    Map<String,Object> saveReview(long owner, String place, int rating, String comment, String companion, boolean isDemo, String name, String nameEn) throws SQLException {
        try (Connection c = users.connection()) {
            try (PreparedStatement s = c.prepareStatement("INSERT INTO reviews(user_id,place_id,rating,comment,companion,is_demo,place_name,place_name_en,updated_at) VALUES(?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP) ON DUPLICATE KEY UPDATE rating=VALUES(rating),comment=VALUES(comment),companion=VALUES(companion),is_demo=VALUES(is_demo),place_name=IF(VALUES(place_name)='',place_name,VALUES(place_name)),place_name_en=IF(VALUES(place_name_en)='',place_name_en,VALUES(place_name_en)),updated_at=CURRENT_TIMESTAMP")) {
                s.setLong(1, owner); s.setString(2, place); s.setInt(3, rating); s.setString(4, comment); s.setString(5, companion); s.setBoolean(6, isDemo);s.setString(7,name);s.setString(8,nameEn);s.executeUpdate();
            }
            try (PreparedStatement s = c.prepareStatement("SELECT " + REVIEW_FIELDS + " FROM reviews WHERE user_id=? AND place_id=?")) {
                s.setLong(1, owner); s.setString(2, place);
                try (ResultSet r = s.executeQuery()) { r.next(); return review(r, owner); }
            }
        }
    }

    private Map<String,Object> review(ResultSet r, long viewer) throws SQLException {
        Map<String,Object> item=new LinkedHashMap<>();
        item.put("id",r.getLong("id"));item.put("place_id",r.getString("place_id"));item.put("rating",r.getInt("rating"));
        item.put("comment",r.getString("comment"));item.put("companion",r.getString("companion"));item.put("is_demo",r.getBoolean("is_demo"));
        item.put("created_at",r.getTimestamp("created_at").toInstant().toString());
        Timestamp updated=r.getTimestamp("updated_at");item.put("updated_at",updated==null?null:updated.toInstant().toString());
        String name=r.getString("place_name");item.put("place_name",name==null||name.isBlank()?r.getString("place_id"):name);
        item.put("place_name_en",r.getString("place_name_en"));item.put("is_mine",r.getLong("user_id")==viewer);
        return item;
    }

    List<Map<String,Object>> reviewStats() throws SQLException {
        List<Map<String,Object>> items = new ArrayList<>();
        try (Connection c = users.connection(); PreparedStatement s = c.prepareStatement(
                "SELECT place_id,companion,COUNT(*),AVG(rating),SUM(is_demo) FROM reviews GROUP BY place_id,companion ORDER BY place_id,companion"); ResultSet r = s.executeQuery()) {
            while(r.next()) items.add(Map.of("place_id", r.getString(1), "companion", r.getString(2), "count", r.getInt(3), "average", r.getDouble(4), "demo_count", r.getInt(5)));
        }
        return items;
    }
}
